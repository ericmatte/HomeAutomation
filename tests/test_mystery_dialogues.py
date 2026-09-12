"""Les répliques des suspects sont des templates Jinja2 : on les rend ici comme
Home Assistant le ferait, pour vérifier que le jeu est bien tout public — ni
sacres ni joual. Il n'y a plus qu'une seule version.

    python3 -m unittest discover -s tests
"""

import unittest
from pathlib import Path

import yaml
from jinja2 import Template

ROOT = Path(__file__).resolve().parent.parent

SWEARS = [
    "tabarnak",
    "calice",
    "câlice",
    "soulon",
    "miséricorde",
]

# Marqueurs de joual : régionalismes, négations avalées et élisions familières.
# Ce que le TTS prononcerait comme du québécois plutôt que du français standard.
# Chacun est un fragment exact du texte retiré — assez long pour ne pas se
# déclencher sur la forme corrigée (« il arrêtait pas » et non « arrêtait pas »,
# qui matcherait aussi « il n'arrêtait pas »).
JOUAL = [
    "icite",
    "pantoute",
    "heille",
    "chill man",
    "drama",
    "niaiser",
    "vous autres",
    "ben voyons",
    "ben distinguée",
    "y'er",
    "y'avait",
    "j'te ",
    "j'vous",
    "j'lai",
    "pis oui",
    "pis arrêtez",
    "toute qu'un",
    "où c'est que",
    "c'est pas",
    "il arrêtait pas",
    "on va pas",
    "! fouillez pas",
    "ça prouve rien",
    "c'est rien que",
    "j'ai rien vu",
    "je m'en suis jamais servie",
    "ont rapport",
    "meilleur bouteille",
    "aller donc voir",
]

SUSPECTS = ("gardener", "heiress", "butler")
VARIANTS = ("", "laundry")


class UnknownTagLoader(yaml.SafeLoader):
    """configuration.yaml est truffé de !secret / !include, sans intérêt ici."""


UnknownTagLoader.add_multi_constructor("!", lambda loader, suffix, node: None)


def load(name, loader=yaml.SafeLoader):
    with open(ROOT / name, encoding="utf-8") as handle:
        return yaml.load(handle, Loader=loader)


SCRIPTS = load("scripts.yaml")
CONFIG = load("configuration.yaml", UnknownTagLoader)
AUTOMATIONS = {item["id"]: item for item in load("automations.yaml") if "id" in item}
VARIABLES = SCRIPTS["mystery_suspect_speak"]["variables"]


def render(which, suspect, variant="", gun_seen=False, dress_seen=False):
    """Rend `first_line` / `repeat_line` comme Home Assistant le ferait."""
    return Template(VARIABLES[which]).render(
        suspect=suspect,
        variant=variant,
        heiress_gun_seen=gun_seen,
        heiress_dress_seen=dress_seen,
    )


def every_line():
    """Toutes les répliques atteignables, tous suspects et états confondus."""
    for suspect in SUSPECTS:
        for variant in VARIANTS:
            yield render("first_line", suspect, variant=variant)
            for gun_seen in (False, True):
                for dress_seen in (False, True):
                    yield render(
                        "repeat_line",
                        suspect,
                        variant=variant,
                        gun_seen=gun_seen,
                        dress_seen=dress_seen,
                    )


def inspector_messages(steps):
    """Les répliques de l'inspecteur, y compris dans les branches if/then/else."""
    for step in steps:
        if not isinstance(step, dict):
            continue
        if step.get("action") == "script.mystery_inspector_say":
            yield step["data"]["message"]
        for branch in ("then", "else", "sequence"):
            if isinstance(step.get(branch), list):
                yield from inspector_messages(step[branch])


def hardcoded_lines(node):
    """Les répliques écrites en dur dans un script, où qu'elles soient."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("message", "custom_line") and isinstance(value, str):
                yield value
            else:
                yield from hardcoded_lines(value)
    elif isinstance(node, list):
        for value in node:
            yield from hardcoded_lines(value)


def custom_lines():
    """Les répliques ponctuelles, passées en dur par les automations."""
    for automation in AUTOMATIONS.values():
        for action in automation.get("actions", []):
            if action.get("action") != "script.mystery_suspect_speak":
                continue
            data = action.get("data", {})
            if data.get("custom_line"):
                yield data["custom_line"]


class ToutLeJeuEstToutPublic(unittest.TestCase):
    def assertPropre(self, line, banned):
        for word in banned:
            self.assertNotIn(word, line.lower(), f"« {word} » dans : {line}")

    def test_aucun_sacre_dans_les_temoignages(self):
        for line in every_line():
            self.assertPropre(line, SWEARS)

    def test_aucun_joual_dans_les_temoignages(self):
        for line in every_line():
            self.assertPropre(line, JOUAL)

    def test_les_repliques_ponctuelles_sont_nettoyees(self):
        for line in custom_lines():
            self.assertPropre(line, SWEARS + JOUAL)

    def test_le_denouement_est_nettoye(self):
        for message in inspector_messages(SCRIPTS["mystery_denouement"]["sequence"]):
            self.assertPropre(message, SWEARS + JOUAL)

    def test_aucune_replique_en_dur_ne_sacre(self):
        for name, script in SCRIPTS.items():
            if not name.startswith("mystery_"):
                continue
            for text in hardcoded_lines(script):
                self.assertPropre(text, SWEARS + JOUAL)


class EnqueteContinueApresLesTemoignages(unittest.TestCase):
    """Régression : une fois les 3 témoignages recueillis, le jeu passe en phase
    `autopsy_done` pour la chasse aux preuves — les suspects (porte du Jardinier,
    fusil/robe de l'Héritière, bouton du Majordome) doivent rester réactifs
    jusqu'à ce que les 3 codes de preuve soient entrés, pas seulement pendant
    `investigation`.
    """

    def conditions(self):
        return AUTOMATIONS["mystery_suspect_triggers"]["conditions"]

    def test_les_suspects_repondent_aussi_en_autopsy_done(self):
        phase_condition = next(
            c for c in self.conditions() if c["entity_id"] == "input_select.mystery_phase"
        )
        self.assertIn("investigation", phase_condition["state"])
        self.assertIn("autopsy_done", phase_condition["state"])

    def test_les_suspects_se_taisent_une_fois_le_terminal_debloque(self):
        terminal_condition = next(
            c
            for c in self.conditions()
            if c["entity_id"] == "input_boolean.mystery_terminal_unlocked"
        )
        self.assertEqual(terminal_condition["state"], "off")


class HeriereFusilUneSeuleFois(unittest.TestCase):
    """Régression : le capteur de vibration (indice du fusil) ne doit parler
    qu'une fois. Contrairement à la buanderie, qui peut se répéter, chaque
    nouvelle vibration après la première ne doit plus rien déclencher.
    """

    def guard_template(self):
        actions = AUTOMATIONS["mystery_suspect_triggers"]["actions"]
        step = next(a for a in actions if a.get("condition") == "template")
        return Template(step["value_template"])

    def render(self, trigger_id, gun_seen):
        def is_state(entity_id, state):
            assert entity_id == "input_boolean.mystery_heiress_gun_seen"
            return gun_seen == (state == "on")

        trigger = type("Trigger", (), {"id": trigger_id})()
        return self.guard_template().render(trigger=trigger, is_state=is_state) == "True"

    def test_premiere_vibration_passe(self):
        self.assertTrue(self.render("heiress", gun_seen=False))

    def test_vibrations_suivantes_sont_bloquees(self):
        self.assertFalse(self.render("heiress", gun_seen=True))

    def test_la_buanderie_n_est_jamais_bloquee_par_ce_garde(self):
        self.assertTrue(self.render("heiress_laundry", gun_seen=True))
        self.assertTrue(self.render("heiress_laundry", gun_seen=False))


class JoualRetireDuJeu(unittest.TestCase):
    """La fixture garde le texte en joual qui a été retiré du jeu. Elle ne sert
    plus qu'à deux choses : prouver qu'aucun marquer banni n'est mal orthographié
    (sinon il laisserait passer n'importe quoi), et qu'aucune de ces répliques ne
    se rejoue quelque part.
    """

    @staticmethod
    def retirees():
        path = ROOT / "tests/fixtures/mystery_joual_lines.txt"
        rows = path.read_text(encoding="utf-8").splitlines()
        return {row for row in rows if row.strip() and not row.startswith("#")}

    def test_chaque_marqueur_banni_vise_vraiment_du_texte_retire(self):
        corpus = " ".join(self.retirees()).lower()
        for marker in SWEARS + JOUAL:
            self.assertIn(marker, corpus, f"« {marker} » ne vise plus rien")

    def test_aucune_replique_retiree_ne_se_rejoue(self):
        jouees = {" ".join(line.split()) for line in every_line()}
        jouees |= {" ".join(line.split()) for line in custom_lines()}
        self.assertEqual(set(), self.retirees() & jouees)


class MemeEnquete(unittest.TestCase):
    """Le nettoyage n'a touché que la formulation : l'intrigue est intacte."""

    INDICES = {
        "gardener": ["scie", "Majordome", "atelier"],
        "heiress": ["fusil", "trappe", "vin"],
        "butler": ["vin", "Héritière", "buanderie", "héritage"],
    }

    def test_chaque_temoignage_garde_ses_indices(self):
        for suspect, indices in self.INDICES.items():
            line = render("first_line", suspect)
            for indice in indices:
                self.assertIn(
                    indice.lower(),
                    line.lower(),
                    f"{suspect} a perdu « {indice} »",
                )

    def test_la_robe_reste_l_entree_en_matiere_de_la_buanderie(self):
        line = render("first_line", "heiress", variant="laundry")
        self.assertIn("robe", line.lower())
        self.assertIn("linge sale", line.lower())


REGLAGES_DE_DEPART = ("player_name", "start_delay", "real_actors")

# Le seul réglage qui garde un défaut, et pourquoi : partir tout de suite est le
# cas courant, et se tromper ne coûte qu'une attente. Les autres décrivent la
# partie et doivent être posés explicitement.
DEFAUTS_DE_DEPART = {"start_delay": 0}

MISE_EN_PLACE = "checklist"

DESCRIPTIONS_ATTENDUES = {
    "real_actors": "Coupe les voix de l'Héritière et du Jardinier.",
}


class ScriptWiring(unittest.TestCase):
    def test_les_reglages_du_script_de_depart_sont_obligatoires(self):
        """Aucun défaut : chaque appel doit fournir explicitement ses réglages."""
        for name in REGLAGES_DE_DEPART:
            field = SCRIPTS["mystery_start"]["fields"][name]
            self.assertTrue(field["required"], f"{name} devrait être obligatoire")
            if name in DEFAUTS_DE_DEPART:
                self.assertEqual(field["default"], DEFAUTS_DE_DEPART[name])
            else:
                self.assertNotIn("default", field, f"{name} a un défaut silencieux")

    def test_le_script_de_depart_n_expose_rien_d_autre(self):
        self.assertEqual(
            set(SCRIPTS["mystery_start"]["fields"]),
            set(REGLAGES_DE_DEPART) | {MISE_EN_PLACE},
        )

    def test_le_helper_vrais_acteurs_existe(self):
        self.assertIn("mystery_real_actors", CONFIG["input_boolean"])

    def test_le_script_de_depart_expose_le_toggle_vrais_acteurs(self):
        field = SCRIPTS["mystery_start"]["fields"]["real_actors"]
        self.assertIn("boolean", field["selector"])
        self.assertTrue(field["required"])

    def test_le_script_de_depart_pose_le_helper_vrais_acteurs(self):
        sequence = yaml.dump(SCRIPTS["mystery_start"]["sequence"], allow_unicode=True)
        self.assertIn("input_boolean.mystery_real_actors", sequence)
        self.assertIn("real_actors | bool", sequence)

    def test_le_reset_ne_touche_pas_au_reglage_vrais_acteurs(self):
        sequence = yaml.dump(
            SCRIPTS["mystery_reset_state"]["sequence"], allow_unicode=True
        )
        self.assertNotIn("mystery_real_actors", sequence)


class VraisActeursCoupentLaVoixSaufMajordome(unittest.TestCase):
    """Régression : le toggle "Real actors" ne doit museler que le Jardinier et
    l'Héritière — le Majordome, sans acteur, garde toujours sa voix synthétique.
    """

    def voice_enabled(self, suspect, real_actors):
        def is_state(entity_id, state):
            assert entity_id == "input_boolean.mystery_real_actors"
            return real_actors == (state == "on")

        template = Template(VARIABLES["voice_enabled"])
        return template.render(suspect=suspect, is_state=is_state) == "True"

    def test_sans_vrais_acteurs_tout_le_monde_parle(self):
        for suspect in SUSPECTS:
            self.assertTrue(self.voice_enabled(suspect, real_actors=False))

    def test_avec_vrais_acteurs_le_jardinier_et_l_heritiere_se_taisent(self):
        self.assertFalse(self.voice_enabled("gardener", real_actors=True))
        self.assertFalse(self.voice_enabled("heiress", real_actors=True))

    def test_avec_vrais_acteurs_le_majordome_parle_quand_meme(self):
        self.assertTrue(self.voice_enabled("butler", real_actors=True))

    def test_le_halo_de_l_heritiere_ne_depend_pas_de_la_voix(self):
        """Vrais acteurs ou pas, le lustre monte pendant qu'elle parle : le halo
        est de la mise en scène, pas de la sortie audio."""
        steps = SCRIPTS["mystery_suspect_speak"]["sequence"]
        glow = [s for s in steps if "mystery_sonos_glow" in yaml.dump(s)]
        self.assertEqual(len(glow), 1, "le halo devrait apparaître une seule fois")
        self.assertNotIn("voice_enabled", yaml.dump(glow[0]))
        self.assertIn("heiress", glow[0]["if"])


class DenouementSurLeMurDImages(unittest.TestCase):
    """Régression : la révélation finale se joue sur l'écran du terminal, plus
    au théâtre — aucune animation de lumière/rideau ni la TV du théâtre.
    """

    def sequence_text(self):
        return yaml.dump(SCRIPTS["mystery_denouement"]["sequence"], allow_unicode=True)

    def test_aucune_reference_au_theatre(self):
        sequence = self.sequence_text()
        for entity in (
            "media_player.theatre_tv",
            "light.theatre",
            "cover.theatre_left_shade",
            "cover.theatre_middle_shade",
            "cover.theatre_right_shade",
            "light.wooden_lamp",
            "light.metal_lamp",
            "light.bad_light",
        ):
            self.assertNotIn(entity, sequence, f"{entity} encore référencé dans le dénouement")

    def test_la_video_est_envoyee_par_evenement(self):
        success_steps = SCRIPTS["mystery_denouement"]["sequence"][0]["then"]
        reveal = next(s for s in success_steps if "event" in s)
        self.assertEqual(reveal["event"], "mystery_terminal_reveal")
        self.assertEqual(
            reveal["event_data"]["media_content_id"],
            "media-source://media_source/local/Final Reveal.mp4",
        )


if __name__ == "__main__":
    unittest.main()


class LaRevelationSurvitAUnRechargement(unittest.TestCase):
    """Régression : l'événement `mystery_terminal_reveal` se perd si le terminal
    n'est pas ouvert. Un helper garde la vidéo pour que la carte la retrouve.
    """

    MEDIA = "media-source://media_source/local/Final Reveal.mp4"

    def test_le_helper_existe(self):
        self.assertIn("mystery_reveal_media", CONFIG["input_text"])

    def test_le_denouement_ecrit_la_video_dans_le_helper(self):
        success_steps = SCRIPTS["mystery_denouement"]["sequence"][0]["then"]
        setter = next(
            s for s in success_steps
            if s.get("target", {}).get("entity_id") == "input_text.mystery_reveal_media"
        )
        self.assertEqual(setter["action"], "input_text.set_value")
        self.assertEqual(setter["data"]["value"], self.MEDIA)

    def test_le_reset_vide_le_helper(self):
        """Sinon la partie suivante rouvrirait sur la révélation de la précédente."""
        setter = next(
            s for s in SCRIPTS["mystery_reset_state"]["sequence"]
            if s.get("target", {}).get("entity_id") == "input_text.mystery_reveal_media"
        )
        self.assertEqual(setter["data"]["value"], "")

    def test_la_carte_lit_le_helper(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('revealMedia: "input_text.mystery_reveal_media"', card)


class TourDHonneurApresLaVideo(unittest.TestCase):
    """Le théâtre est hors-jeu. Les lumières de fête restent déclenchées par
    script.mystery_victory_lap quand la vidéo se termine ; la musique, elle,
    joue désormais côté navigateur sur l'écran CCTV — comme la voix de
    l'inspecteur — pour ne plus dépendre du Sonos.
    """

    def test_le_script_existe(self):
        self.assertIn("mystery_victory_lap", SCRIPTS)

    def test_il_allume_les_lampes(self):
        sequence = yaml.dump(SCRIPTS["mystery_victory_lap"]["sequence"], allow_unicode=True)
        self.assertIn("prism", sequence)

    def test_il_ne_joue_plus_sur_le_sonos(self):
        sequence = yaml.dump(SCRIPTS["mystery_victory_lap"]["sequence"], allow_unicode=True)
        self.assertNotIn("Jamie Foxx", sequence)
        self.assertNotIn("media_player.sonos", sequence)

    def test_il_ne_touche_plus_a_la_tv_du_theatre(self):
        sequence = yaml.dump(SCRIPTS["mystery_victory_lap"]["sequence"], allow_unicode=True)
        self.assertNotIn("theatre", sequence)

    def test_la_carte_declenche_les_lampes_et_la_musique_a_la_fin_de_la_video(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        finish = card.split("_finishReveal() {", 1)[1].split("\n  }", 1)[0]
        self.assertIn("script.mystery_victory_lap", finish)
        self.assertIn("_playVictoryMusic", finish)

    def test_la_musique_reste_le_meme_fichier_qu_avant(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "media-source://media_source/local/Jamie Foxx - Winner ft Justin Timberlake  TI.mp3",
            card,
        )


class DossierEtAccusationSurLeMurDImages(unittest.TestCase):
    """Régression : le dossier confidentiel et toute la procédure d'accusation
    se jouent sur le mur d'images (CCTV), pas sur l'écran de saisie. Celui-ci
    passe au noir pendant ce temps, synchronisé via un helper partagé — les
    messages de l'inspecteur restent le seul contenu qui continue d'y
    apparaître.
    """

    def test_le_helper_de_synchronisation_existe(self):
        self.assertIn("mystery_dossier_open", CONFIG["input_boolean"])

    def test_le_reset_remet_le_helper_a_off(self):
        sequence = yaml.dump(SCRIPTS["mystery_reset_state"]["sequence"], allow_unicode=True)
        self.assertIn("input_boolean.mystery_dossier_open", sequence)

    def test_la_carte_ouvre_le_dossier_via_le_helper_plutot_que_localement(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('dossierOpen: "input_boolean.mystery_dossier_open"', card)

    def test_le_dossier_et_la_confirmation_vivent_sur_le_mur_d_images(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        html_cctv, html_code = card.split("const HTML_CCTV", 1)[1], card.split(
            "const HTML_CODE", 1
        )[1].split("const HTML_CCTV", 1)[0]
        self.assertIn('id="ovDossier"', html_cctv)
        self.assertIn('id="ovConfirm"', html_cctv)
        self.assertNotIn('id="ovDossier"', html_code)
        self.assertNotIn('id="ovConfirm"', html_code)

    def test_l_ecran_de_saisie_a_un_fond_noir_pour_le_dossier(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        html_code = card.split("const HTML_CODE", 1)[1].split("const HTML_CCTV", 1)[0]
        self.assertIn('id="ovBlackout"', html_code)

    def test_le_bouton_fermer_relance_le_reset_de_la_partie(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('id="revealCloseBtn"', card)
        self.assertIn("script.reset_after_escape_roome", card)


class LeRobotNeSertQuAuxIndices(unittest.TestCase):
    """Le robot est sorti du jeu de dialogue : il ne bouge plus que sur demande
    d'indice depuis le mur d'images, jamais en réaction à un témoignage.
    """

    def test_aucun_temoignage_ne_parle_du_robot(self):
        for line in every_line():
            self.assertNotIn("robot", line.lower(), f"« {line[:70]}… »")

    def test_aucune_replique_ponctuelle_ne_parle_du_robot(self):
        for line in custom_lines():
            self.assertNotIn("robot", line.lower(), f"« {line[:70]}… »")

    def test_un_temoignage_ne_deplace_plus_le_robot(self):
        sequence = yaml.dump(
            SCRIPTS["mystery_suspect_speak"]["sequence"], allow_unicode=True
        )
        self.assertNotIn("mystery_roby_goto", sequence)

    def test_seul_le_bouton_indice_deplace_le_robot(self):
        appelants = {
            name for name, script in SCRIPTS.items()
            if "mystery_roby_goto" in yaml.dump(script, allow_unicode=True)
            and name != "mystery_roby_goto"
        }
        self.assertEqual(appelants, {"mystery_hint_request"})

    def test_aucune_automation_ne_deplace_le_robot(self):
        for name, automation in AUTOMATIONS.items():
            self.assertNotIn(
                "mystery_roby_goto",
                yaml.dump(automation, allow_unicode=True),
                f"{name} déplace encore le robot",
            )


class LesDeuxIndicesDuMurDImages(unittest.TestCase):
    """Un indice par suspect fouillable : l'Héritière mène à la trappe du foyer
    (le fusil), le Majordome à l'étagère à vins (le poison).
    """

    def destination(self, suspect):
        template = Template(SCRIPTS["mystery_hint_request"]["variables"]["destination"])
        return template.render(suspect=suspect)

    def test_l_heritiere_envoie_le_robot_a_la_trappe(self):
        self.assertEqual(self.destination("heiress"), "trap")

    def test_le_majordome_envoie_le_robot_a_l_etagere_a_vins(self):
        self.assertEqual(self.destination("butler"), "wine")

    def test_les_deux_destinations_sont_connues_du_script_de_trajet(self):
        options = SCRIPTS["mystery_roby_goto"]["fields"]["destination"]["selector"]["select"]["options"]
        for suspect in ("heiress", "butler"):
            self.assertIn(self.destination(suspect), options)

    def test_le_bouton_indice_du_mur_couvre_les_deux_suspects(self):
        card = (ROOT / "www/custom-lovelace/mystery-terminal-card.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('{ 1: "heiress", 2: "butler" }', card)


class ListeDeMiseEnPlaceInerte(unittest.TestCase):
    """Une liste à cocher soi-même, rien de plus. Si elle finissait par piloter
    quoi que ce soit, l'oublier pourrait saboter une partie — c'est exactement
    ce qu'on refuse.
    """

    def field(self):
        return SCRIPTS["mystery_start"]["fields"][MISE_EN_PLACE]

    def test_c_est_une_seule_case_a_cocher(self):
        self.assertIn("boolean", self.field()["selector"])

    def test_elle_ne_peut_pas_bloquer_un_depart(self):
        field = self.field()
        self.assertFalse(field.get("required"), "la liste est obligatoire")
        self.assertNotIn("default", field, "la liste a un défaut")

    def test_un_element_par_ligne_sous_le_titre(self):
        field = self.field()
        self.assertEqual(field["name"], "Mise en place")
        elements = field["description"].split("\n")
        self.assertEqual(len(elements), 6)
        for ligne in elements:
            self.assertTrue(ligne.startswith("✓ "), f"« {ligne} » n'est pas un item")

    def test_elle_n_est_lue_nulle_part(self):
        partout = yaml.dump([SCRIPTS, AUTOMATIONS, CONFIG], allow_unicode=True)
        self.assertEqual(
            partout.count(MISE_EN_PLACE), 1,
            f"{MISE_EN_PLACE} apparaît ailleurs que dans sa déclaration",
        )

    def test_seuls_les_modes_de_jeu_et_la_liste_sont_decrits(self):
        fields = SCRIPTS["mystery_start"]["fields"]
        decrits = {n for n, f in fields.items() if f.get("description")}
        self.assertEqual(decrits, set(DESCRIPTIONS_ATTENDUES) | {MISE_EN_PLACE})
        for name, attendue in DESCRIPTIONS_ATTENDUES.items():
            self.assertEqual(fields[name]["description"], attendue)


class LeCouloirNeClignotePlusDansLaV2(unittest.TestCase):
    """`light.hallway_lights` éclaire un couloir de passage. `mystery_guide_path`
    fait clignoter chaque lumière trois fois avant de la laisser en veilleuse :
    sur ce couloir-là, ça dérange toute la maison. La v1 « TEA » y a toujours
    droit — les deux jeux coexistent, on ne touche pas au premier.
    """

    COULOIR = "light.hallway_lights"

    def test_aucun_script_de_la_v2_ne_le_touche(self):
        for name, script in SCRIPTS.items():
            if not name.startswith("mystery_"):
                continue
            self.assertNotIn(
                self.COULOIR, yaml.dump(script, allow_unicode=True),
                f"le script {name} fait encore clignoter le couloir",
            )

    def test_aucune_automation_de_la_v2_ne_le_touche(self):
        for name, automation in AUTOMATIONS.items():
            if not str(name).startswith("mystery"):
                continue
            self.assertNotIn(
                self.COULOIR, yaml.dump(automation, allow_unicode=True),
                f"l'automation {name} fait encore clignoter le couloir",
            )

    def test_les_parcours_de_la_v2_gardent_au_moins_une_lumiere(self):
        """Retirer le couloir ne doit pas laisser un guidage sans balise."""
        sources = [s for n, s in SCRIPTS.items() if n.startswith("mystery_")]
        sources += [a for n, a in AUTOMATIONS.items() if str(n).startswith("mystery")]
        parcours = [
            step["data"]["lights"]
            for source in sources
            for step in self.etapes(source)
            if step.get("action") == "script.mystery_guide_path"
        ]
        self.assertTrue(parcours, "plus aucun guidage lumineux dans la v2")
        for lights in parcours:
            self.assertTrue(lights, "un guidage sans aucune lumière")

    def etapes(self, node):
        if isinstance(node, dict):
            if "action" in node:
                yield node
            for value in node.values():
                yield from self.etapes(value)
        elif isinstance(node, list):
            for value in node:
                yield from self.etapes(value)

    def test_la_v1_garde_son_clignotement_de_couloir(self):
        """Les deux salles coexistent : nettoyer la v2 ne doit pas amputer la v1."""
        self.assertIn(self.COULOIR, yaml.dump(SCRIPTS["escape_room"], allow_unicode=True))
        self.assertIn(
            self.COULOIR, yaml.dump(AUTOMATIONS["1768618057000"], allow_unicode=True)
        )


class PlusDeModeExplicite(unittest.TestCase):
    """Le choix de version a disparu : il ne reste que la version nettoyée. Un
    reste de plomberie rallumerait un aiguillage que plus personne ne pose, donc
    dont l'état ne serait jamais celui qu'on croit.
    """

    RESTES = ("explicit_mode", "mystery_kid_friendly", "custom_line_kid")

    def test_rien_ne_subsiste_dans_la_configuration(self):
        partout = yaml.dump([SCRIPTS, AUTOMATIONS, CONFIG], allow_unicode=True)
        for reste in self.RESTES:
            self.assertNotIn(reste, partout)

    def test_le_helper_n_existe_plus(self):
        self.assertNotIn("mystery_kid_friendly", CONFIG["input_boolean"])

    def test_les_repliques_n_ont_plus_de_variante(self):
        for key in ("first_line", "repeat_line", "line"):
            self.assertIn(key, VARIABLES)
            for suffixe in ("_kid", "_original"):
                self.assertNotIn(key + suffixe, VARIABLES)

    def test_le_script_de_depart_ne_propose_plus_le_choix(self):
        for field in SCRIPTS["mystery_start"]["fields"]:
            self.assertNotIn(field, self.RESTES)

    def test_la_doc_ne_parle_plus_de_deux_versions(self):
        doc = (ROOT / "dashboards/mystery-dialogues.md").read_text(encoding="utf-8")
        for reste in self.RESTES + ("Explicit mode", "tout public**"):
            self.assertNotIn(reste, doc)


class LesTroisPreuvesNAllumentPlusLaTele(unittest.TestCase):
    """Régression : entrer le 3e code de preuve ne doit plus allumer
    media_player.theatre_tv. La doc (T4.2) est claire : « Rien à 3/3 : la
    séquence de déverrouillage à l'écran suffit déjà. »
    """

    EVIDENCE = [
        "input_boolean.mystery_evidence_saw",
        "input_boolean.mystery_evidence_gun",
        "input_boolean.mystery_evidence_poison",
    ]

    def actions_a_trois_preuves(self):
        actions = AUTOMATIONS["mystery_evidence_code"]["actions"]
        step = next(
            a
            for a in actions
            if "then" in a
            and any(
                isinstance(c, dict) and c.get("entity_id") == self.EVIDENCE
                for c in a.get("if", [])
            )
        )
        return step["then"]

    def test_le_terminal_se_debloque_toujours(self):
        actions = self.actions_a_trois_preuves()
        self.assertTrue(
            any(
                a.get("action") == "input_boolean.turn_on"
                and a.get("target", {}).get("entity_id") == "input_boolean.mystery_terminal_unlocked"
                for a in actions
            )
        )

    def test_la_tele_ne_s_allume_plus(self):
        actions = self.actions_a_trois_preuves()
        self.assertFalse(
            any(
                a.get("action") == "media_player.turn_on"
                and a.get("target", {}).get("entity_id") == "media_player.theatre_tv"
                for a in actions
            )
        )


class LumiereBuanderieIgnoreePendantLeJeu(unittest.TestCase):
    """Régression : la buanderie sert d'indice dans l'escape room v2 (porte de
    l'Héritière). L'automation domestique qui allume/éteint light.laundry sur
    cette même porte ne doit pas s'en mêler tant qu'une partie est en cours —
    aucune lumière réelle ne doit bouger pendant le jeu.
    """

    def automation(self):
        return AUTOMATIONS["1759028691915"]

    def test_alias_est_bien_celui_attendu(self):
        self.assertEqual(self.automation()["alias"], "Laundry light on when door opens")

    def test_l_automation_est_desactivee_pendant_une_partie(self):
        conditions = self.automation()["conditions"]
        phase_condition = next(
            (c for c in conditions if c.get("entity_id") == "input_select.mystery_phase"),
            None,
        )
        self.assertIsNotNone(
            phase_condition, "aucune condition sur input_select.mystery_phase"
        )
        self.assertEqual(phase_condition["state"], "idle")
