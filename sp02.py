import csv
from pathlib import Path


CSV_PATH = "essai10.csv"
DUREE_LED = 3.076
DUREE_PAUSE = 0.512
if CSV_PATH == "essai11.csv":
    DEBUT_CYCLE = 4.715
if CSV_PATH == "essai12.csv":
    DEBUT_CYCLE = 6.473
else:
    DEBUT_CYCLE = 6.441
AFFICHER_GRAPHIQUE = True
ANALYSER_AC_DC = True
FREQUENCE_AC_HZ = 1
TAILLE_SOUS_FENETRE_S = None
FRACTION_MIN_FENETRE_COMPLETE = 0.9
AFFICHER_TENDANCES_AC_DC = True
NB_MAX_FENETRES_TRACEES_PAR_LED = 2
TAILLE_LISSAGE_ENVELOPPE = None
FRACTION_LISSAGE_SIGNAUX = 0.06
FRACTION_DISTANCE_MIN_EXTREMA = 0.7
MARGE_BORD_FENETRE_S = 0.2

ED1 = 3796.0
ED2 = 924.0
EO2 = 1220.0
EO1 = 488.0


def lire_csv_moku(path):
    lignes = []

    with open(path, "r", encoding="utf-8", newline="") as fichier:
        for ligne in fichier:
            if ligne.startswith("%"):
                continue

            row = next(csv.reader([ligne]))
            if len(row) < 2:
                continue

            lignes.append(
                {
                    "temps": float(row[0].strip()),
                    "tension": float(row[1].strip()),
                }
            )

    if not lignes:
        raise ValueError(f"Aucune donnee exploitable dans {path}")

    return lignes


def determiner_segment(temps, duree_led, duree_pause, debut_cycle):
    cycle = (2.0 * duree_led) + (2.0 * duree_pause)
    position = (temps - debut_cycle) % cycle

    if position < duree_led:
        return "Led1"

    position -= duree_led
    if position < duree_pause:
        return "no light"

    position -= duree_pause
    if position < duree_led:
        return "Led2"

    return "no light"


def decouper_donnees(lignes, duree_led=3.075, duree_pause=0.511, debut_cycle=0.0):
    groupes = {
        "Led1": [],
        "Led2": [],
        "no light": [],
    }
    lignes_annotees = []

    for ligne in lignes:
        segment = determiner_segment(
            ligne["temps"],
            duree_led,
            duree_pause,
            debut_cycle,
        )
        ligne_annotee = {
            "temps": ligne["temps"],
            "tension": ligne["tension"],
            "segment": segment,
        }
        lignes_annotees.append(ligne_annotee)
        groupes[segment].append(ligne_annotee)

    return lignes_annotees, groupes


def ecrire_csv(path, lignes):
    with open(path, "w", encoding="utf-8", newline="") as fichier:
        writer = csv.writer(fichier)
        writer.writerow(["temps_s", "tension_V", "segment"])
        for ligne in lignes:
            writer.writerow(
                [
                    f"{ligne['temps']:.10f}",
                    f"{ligne['tension']:.10f}",
                    ligne["segment"],
                ]
            )


def calculer_moyenne(valeurs):
    return sum(valeurs) / len(valeurs)


def calculer_spo2_depuis_ratio(ratio_r):
    denominateur = (ED1 - EO1) + ratio_r * (EO2 - ED2)
    if denominateur == 0:
        return None

    spo2_fraction = (ED1 - ratio_r * ED2) / denominateur
    return 100.0 * spo2_fraction


def lisser_serie(valeurs, taille_fenetre):
    if taille_fenetre <= 1 or len(valeurs) < 2:
        return valeurs[:]

    demi = taille_fenetre // 2
    valeurs_lissees = []

    for index in range(len(valeurs)):
        debut = max(0, index - demi)
        fin = min(len(valeurs), index + demi + 1)
        bloc = valeurs[debut:fin]
        valeurs_lissees.append(sum(bloc) / len(bloc))

    return valeurs_lissees


def arrondir_impair(valeur):
    entier = max(1, int(round(valeur)))
    if entier % 2 == 0:
        entier += 1
    return entier


def resoudre_parametres_enveloppe():
    if FREQUENCE_AC_HZ <= 0:
        raise ValueError("FREQUENCE_AC_HZ doit etre strictement positive.")

    periode = 1.0 / FREQUENCE_AC_HZ
    taille_sous_fenetre_s = TAILLE_SOUS_FENETRE_S
    if taille_sous_fenetre_s is None:
        taille_sous_fenetre_s = 0.20 * periode

    taille_lissage = TAILLE_LISSAGE_ENVELOPPE
    if taille_lissage is None:
        taille_lissage = arrondir_impair(0.60 * periode / taille_sous_fenetre_s)

    return taille_sous_fenetre_s, taille_lissage


def resoudre_parametres_extrema(fs):
    periode = 1.0 / FREQUENCE_AC_HZ
    taille_lissage_signal = arrondir_impair(FRACTION_LISSAGE_SIGNAUX * periode * fs)
    distance_min_extrema = max(1, int(round(FRACTION_DISTANCE_MIN_EXTREMA * periode * fs)))
    return taille_lissage_signal, distance_min_extrema


def detecter_extrema_locaux(temps, signal, mode, distance_min):
    if len(signal) < 3:
        return []

    if mode not in {"max", "min"}:
        raise ValueError("mode doit etre 'max' ou 'min'.")

    extrema = []

    for index in range(1, len(signal) - 1):
        gauche = signal[index - 1]
        centre = signal[index]
        droite = signal[index + 1]

        if mode == "max":
            est_extremum = centre >= gauche and centre >= droite and (centre > gauche or centre > droite)
            plus_extreme = lambda a, b: a["valeur"] >= b["valeur"]
        else:
            est_extremum = centre <= gauche and centre <= droite and (centre < gauche or centre < droite)
            plus_extreme = lambda a, b: a["valeur"] <= b["valeur"]

        if not est_extremum:
            continue

        candidat = {"temps": temps[index], "valeur": centre}

        if not extrema or index - extrema[-1]["index"] >= distance_min:
            extrema.append({"index": index, **candidat})
            continue

        if plus_extreme(candidat, extrema[-1]):
            extrema[-1] = {"index": index, **candidat}

    return extrema


def etendre_extrema_aux_bords(temps, signal, extrema, mode):
    if not temps:
        return []

    valeur_bord_debut = signal[0]
    valeur_bord_fin = signal[-1]

    points = [{"temps": point["temps"], "valeur": point["valeur"]} for point in extrema]
    if not points:
        return [
            {"temps": temps[0], "valeur": valeur_bord_debut},
            {"temps": temps[-1], "valeur": valeur_bord_fin},
        ]

    if points[0]["temps"] > temps[0]:
        points.insert(0, {"temps": temps[0], "valeur": points[0]["valeur"]})
    if points[-1]["temps"] < temps[-1]:
        points.append({"temps": temps[-1], "valeur": points[-1]["valeur"]})

    return points


def interpoler_valeurs(points, temps_cibles):
    if not points:
        return [0.0 for _ in temps_cibles]

    if len(points) == 1:
        return [points[0]["valeur"] for _ in temps_cibles]

    resultats = []
    index = 0

    for temps_cible in temps_cibles:
        while index + 1 < len(points) and points[index + 1]["temps"] < temps_cible:
            index += 1

        if temps_cible <= points[0]["temps"]:
            resultats.append(points[0]["valeur"])
            continue

        if temps_cible >= points[-1]["temps"]:
            resultats.append(points[-1]["valeur"])
            continue

        gauche = points[index]
        droite = points[index + 1]
        delta_t = droite["temps"] - gauche["temps"]
        if delta_t <= 0:
            resultats.append(gauche["valeur"])
            continue

        alpha = (temps_cible - gauche["temps"]) / delta_t
        resultats.append(gauche["valeur"] * (1.0 - alpha) + droite["valeur"] * alpha)

    return resultats


def extraire_zone_interieure(lignes, marge_bord_fenetre_s):
    if not lignes:
        return []

    temps_debut = lignes[0]["temps"] + marge_bord_fenetre_s
    temps_fin = lignes[-1]["temps"] - marge_bord_fenetre_s

    if temps_debut >= temps_fin:
        return lignes[:]

    lignes_interieures = [
        ligne
        for ligne in lignes
        if temps_debut <= ligne["temps"] <= temps_fin
    ]

    return lignes_interieures if lignes_interieures else lignes[:]


def exporter_resultats(fichier_entree, lignes_annotees, groupes):
    base = fichier_entree.with_suffix("")

    fichier_annote = base.with_name(f"{base.name}_segments.csv")
    ecrire_csv(fichier_annote, lignes_annotees)

    sorties = {"all": fichier_annote}
    for nom_segment, lignes in groupes.items():
        suffixe = nom_segment.lower().replace(" ", "_")
        sortie = base.with_name(f"{base.name}_{suffixe}.csv")
        ecrire_csv(sortie, lignes)
        sorties[nom_segment] = sortie

    return sorties


def construire_fenetres_led(lignes_annotees, duree_led, fraction_min_fenetre_complete):
    fenetres = {"Led1": [], "Led2": []}
    if not lignes_annotees:
        return fenetres

    segment_actuel = lignes_annotees[0]["segment"]
    buffer = []

    for ligne in lignes_annotees:
        if ligne["segment"] == segment_actuel:
            buffer.append(ligne)
            continue

        if segment_actuel in fenetres and buffer:
            duree = buffer[-1]["temps"] - buffer[0]["temps"]
            if duree >= duree_led * fraction_min_fenetre_complete:
                fenetres[segment_actuel].append(buffer)

        segment_actuel = ligne["segment"]
        buffer = [ligne]

    if segment_actuel in fenetres and buffer:
        duree = buffer[-1]["temps"] - buffer[0]["temps"]
        if duree >= duree_led * fraction_min_fenetre_complete:
            fenetres[segment_actuel].append(buffer)

    return fenetres


def decouper_en_sous_fenetres(lignes, taille_sous_fenetre_s):
    if not lignes:
        return []

    sous_fenetres = []
    debut = lignes[0]["temps"]
    fin = debut + taille_sous_fenetre_s
    buffer = []

    for ligne in lignes:
        temps = ligne["temps"]
        if temps < fin:
            buffer.append(ligne)
            continue

        if buffer:
            sous_fenetres.append(buffer)

        while temps >= fin:
            debut = fin
            fin = debut + taille_sous_fenetre_s

        buffer = [ligne]

    if buffer:
        sous_fenetres.append(buffer)

    return sous_fenetres


def analyser_fenetre_led(
    lignes,
    led,
    index_fenetre,
    taille_sous_fenetre_s,
    taille_lissage_enveloppe,
):
    lignes_interieures = extraire_zone_interieure(lignes, MARGE_BORD_FENETRE_S)
    sous_fenetres = decouper_en_sous_fenetres(lignes_interieures, taille_sous_fenetre_s)
    if not sous_fenetres or len(lignes_interieures) < 3:
        return None, [], []

    temps = [ligne["temps"] for ligne in lignes_interieures]
    tensions = [ligne["tension"] for ligne in lignes_interieures]
    dt = temps[1] - temps[0] if len(temps) >= 2 else taille_sous_fenetre_s
    fs = 1.0 / dt if dt > 0 else 1.0
    taille_lissage_signal, distance_min_extrema = resoudre_parametres_extrema(fs)
    signal_lisse = lisser_serie(tensions, taille_lissage_signal)

    maxima = detecter_extrema_locaux(temps, signal_lisse, "max", distance_min_extrema)
    minima = detecter_extrema_locaux(temps, signal_lisse, "min", distance_min_extrema)

    maxima = etendre_extrema_aux_bords(temps, signal_lisse, maxima, "max")
    minima = etendre_extrema_aux_bords(temps, signal_lisse, minima, "min")

    temps_centres = [0.5 * (bloc[0]["temps"] + bloc[-1]["temps"]) for bloc in sous_fenetres]
    enveloppe_max = interpoler_valeurs(maxima, temps_centres)
    enveloppe_min = interpoler_valeurs(minima, temps_centres)

    enveloppe_min = lisser_serie(enveloppe_min, taille_lissage_enveloppe)
    enveloppe_max = lisser_serie(enveloppe_max, taille_lissage_enveloppe)

    details = []
    for index_sous_fenetre, (bloc, env_min, env_max) in enumerate(
        zip(sous_fenetres, enveloppe_min, enveloppe_max),
        start=1,
    ):
        temps_bloc = [ligne["temps"] for ligne in bloc]
        dc = env_max
        ac = env_max - env_min
        details.append(
            {
                "led": led,
                "fenetre_index": index_fenetre,
                "sous_fenetre_index": index_sous_fenetre,
                "temps_debut_s": temps_bloc[0],
                "temps_fin_s": temps_bloc[-1],
                "temps_centre_s": 0.5 * (temps_bloc[0] + temps_bloc[-1]),
                "enveloppe_min_V": env_min,
                "enveloppe_max_V": env_max,
                "dc_V": dc,
                "ac_V": ac,
            }
        )

    dc_moyen = calculer_moyenne([detail["dc_V"] for detail in details])
    ac_moyen = calculer_moyenne([detail["ac_V"] for detail in details])
    env_min_moyenne = calculer_moyenne([detail["enveloppe_min_V"] for detail in details])
    env_max_moyenne = calculer_moyenne([detail["enveloppe_max_V"] for detail in details])

    resume = {
        "led": led,
        "fenetre_index": index_fenetre,
        "temps_debut_s": lignes[0]["temps"],
        "temps_fin_s": lignes[-1]["temps"],
        "duree_s": lignes[-1]["temps"] - lignes[0]["temps"],
        "nb_points": len(lignes),
        "nb_sous_fenetres": len(details),
        "enveloppe_min_moyenne_V": env_min_moyenne,
        "enveloppe_max_moyenne_V": env_max_moyenne,
        "dc_moyen_V": dc_moyen,
        "ac_moyen_V": ac_moyen,
        "ac_sur_dc": (ac_moyen / dc_moyen) if dc_moyen else 0.0,
    }

    extrema = []
    for point in minima:
        extrema.append(
            {
                "led": led,
                "fenetre_index": index_fenetre,
                "type_extremum": "min",
                "temps_s": point["temps"],
                "valeur_V": point["valeur"],
            }
        )
    for point in maxima:
        extrema.append(
            {
                "led": led,
                "fenetre_index": index_fenetre,
                "type_extremum": "max",
                "temps_s": point["temps"],
                "valeur_V": point["valeur"],
            }
        )

    return resume, details, extrema


def analyser_ac_dc_par_led(
    lignes_annotees,
    taille_sous_fenetre_s,
    taille_lissage_enveloppe,
    duree_led,
    fraction_min_fenetre_complete,
):
    fenetres_led = construire_fenetres_led(
        lignes_annotees,
        duree_led,
        fraction_min_fenetre_complete,
    )
    resumes = []
    details = []
    extrema = []

    for led in ("Led1", "Led2"):
        for index_fenetre, lignes in enumerate(fenetres_led[led], start=1):
            resume, details_fenetre, extrema_fenetre = analyser_fenetre_led(
                lignes,
                led,
                index_fenetre,
                taille_sous_fenetre_s,
                taille_lissage_enveloppe,
            )
            if resume is not None:
                resumes.append(resume)
                details.extend(details_fenetre)
                extrema.extend(extrema_fenetre)

    return resumes, details, extrema


def ajouter_spo2_aux_resumes(resumes):
    resumes_led1 = {
        ligne["fenetre_index"]: ligne
        for ligne in resumes
        if ligne["led"] == "Led1"
    }
    resumes_led2 = {
        ligne["fenetre_index"]: ligne
        for ligne in resumes
        if ligne["led"] == "Led2"
    }

    indices_communs = sorted(set(resumes_led1) & set(resumes_led2))
    for index in indices_communs:
        ratio_led1 = resumes_led1[index]["ac_sur_dc"]
        ratio_led2 = resumes_led2[index]["ac_sur_dc"]
        ratio_r = (ratio_led1 / ratio_led2) if ratio_led2 else None
        spo2_pct = calculer_spo2_depuis_ratio(ratio_r) if ratio_r is not None else None

        resumes_led1[index]["ratio_R"] = ratio_r
        resumes_led2[index]["ratio_R"] = ratio_r
        resumes_led1[index]["spo2_pct"] = spo2_pct
        resumes_led2[index]["spo2_pct"] = spo2_pct

    for ligne in resumes:
        ligne.setdefault("ratio_R", None)
        ligne.setdefault("spo2_pct", None)

    return resumes


def ecrire_csv_dicts(path, lignes, colonnes):
    with open(path, "w", encoding="utf-8", newline="") as fichier:
        writer = csv.DictWriter(fichier, fieldnames=colonnes)
        writer.writeheader()
        for ligne in lignes:
            writer.writerow(ligne)


def exporter_analyse_ac_dc(fichier_entree, resumes, details, extrema):
    base = fichier_entree.with_suffix("")
    resume_path = base.with_name(f"{base.name}_acdc_resume.csv")
    details_path = base.with_name(f"{base.name}_acdc_details.csv")
    extrema_path = base.with_name(f"{base.name}_acdc_extrema.csv")

    ecrire_csv_dicts(
        resume_path,
        resumes,
        [
            "led",
            "fenetre_index",
            "temps_debut_s",
            "temps_fin_s",
            "duree_s",
            "nb_points",
            "nb_sous_fenetres",
            "enveloppe_min_moyenne_V",
            "enveloppe_max_moyenne_V",
            "dc_moyen_V",
            "ac_moyen_V",
            "ac_sur_dc",
            "ratio_R",
            "spo2_pct",
        ],
    )
    ecrire_csv_dicts(
        details_path,
        details,
        [
            "led",
            "fenetre_index",
            "sous_fenetre_index",
            "temps_debut_s",
            "temps_fin_s",
            "temps_centre_s",
            "enveloppe_min_V",
            "enveloppe_max_V",
            "dc_V",
            "ac_V",
        ],
    )
    ecrire_csv_dicts(
        extrema_path,
        extrema,
        [
            "led",
            "fenetre_index",
            "type_extremum",
            "temps_s",
            "valeur_V",
        ],
    )

    return {
        "resume": resume_path,
        "details": details_path,
        "extrema": extrema_path,
    }


def afficher_resume_ac_dc(resumes, sorties):
    print("Analyse AC/DC terminee.")
    for led in ("Led1", "Led2"):
        resumes_led = [ligne for ligne in resumes if ligne["led"] == led]
        if not resumes_led:
            print(f"- {led}: aucune fenetre analysee")
            continue

        print(f"- {led}: {len(resumes_led)} fenetres")
        for ligne in resumes_led:
            texte_r = f"{ligne['ratio_R']:.6f}" if ligne["ratio_R"] is not None else "n/a"
            texte_spo2 = f"{ligne['spo2_pct']:.2f} %" if ligne["spo2_pct"] is not None else "n/a"
            print(
                f"  fenetre {ligne['fenetre_index']}: "
                f"DC moyen={ligne['dc_moyen_V']:.6f} V, "
                f"AC moyen={ligne['ac_moyen_V']:.6f} V, "
                f"AC/DC={ligne['ac_sur_dc']:.6f}, "
                f"R={texte_r}, "
                f"SpO2={texte_spo2}"
            )
        ratio_moyen = calculer_moyenne([ligne["ac_sur_dc"] for ligne in resumes_led])
        print(f"  moyenne AC/DC sur {len(resumes_led)} fenetres = {ratio_moyen:.6f}")
        spo2_valides = [ligne["spo2_pct"] for ligne in resumes_led if ligne["spo2_pct"] is not None]
        if spo2_valides:
            print(f"  moyenne SpO2 sur {len(spo2_valides)} fenetres = {calculer_moyenne(spo2_valides):.2f} %")
    print(f"- Resume AC/DC -> {sorties['resume']}")
    print(f"- Detail AC/DC -> {sorties['details']}")
    print(f"- Extrema AC/DC -> {sorties['extrema']}")


def afficher_resume(groupes, sorties):
    print("Decoupage termine.")
    for nom_segment in ("Led1", "Led2", "no light"):
        print(f"- {nom_segment}: {len(groupes[nom_segment])} echantillons -> {sorties[nom_segment]}")
    print(f"- CSV annote complet -> {sorties['all']}")
def tracer_donnees(lignes_annotees, csv_path):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib n'est pas installe : graphique ignore.")
        return

    temps = [ligne["temps"] for ligne in lignes_annotees]
    tensions = [ligne["tension"] for ligne in lignes_annotees]

    couleurs = {
        "Led1": "tab:red",
        "Led2": "tab:blue",
        "no light": "tab:gray",
    }

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(temps, tensions, color="black", linewidth=0.8, alpha=0.35, label="Signal complet")

    for segment in ("Led1", "Led2", "no light"):
        temps_segment = [ligne["temps"] for ligne in lignes_annotees if ligne["segment"] == segment]
        tensions_segment = [ligne["tension"] for ligne in lignes_annotees if ligne["segment"] == segment]
        ax.scatter(
            temps_segment,
            tensions_segment,
            s=4,
            color=couleurs[segment],
            label=segment,
        )

    ax.set_title(f"Signal de {csv_path.name}")
    ax.set_xlabel("Temps (s)")
    ax.set_ylabel("Tension (V)")
    ax.legend()
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    plt.show()


def tracer_tendances_ac_dc(
    lignes_annotees,
    details_ac_dc,
    extrema_ac_dc,
    duree_led,
    fraction_min_fenetre_complete,
):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib n'est pas installe : graphique des tendances ignore.")
        return

    fenetres_led = construire_fenetres_led(
        lignes_annotees,
        duree_led,
        fraction_min_fenetre_complete,
    )

    for led in ("Led1", "Led2"):
        fenetres = fenetres_led[led][:NB_MAX_FENETRES_TRACEES_PAR_LED]
        if not fenetres:
            continue

        fig, axes = plt.subplots(
            len(fenetres),
            1,
            figsize=(12, 4 * len(fenetres)),
            squeeze=False,
        )
        axes = [ligne_axes[0] for ligne_axes in axes]

        for index_local, (ax, fenetre) in enumerate(zip(axes, fenetres), start=1):
            temps = [ligne["temps"] for ligne in fenetre]
            tensions = [ligne["tension"] for ligne in fenetre]
            index_global = index_local

            details_fenetre = [
                detail
                for detail in details_ac_dc
                if detail["led"] == led and detail["fenetre_index"] == index_global
            ]
            extrema_fenetre = [
                point
                for point in extrema_ac_dc
                if point["led"] == led and point["fenetre_index"] == index_global
            ]
            extrema_min = [point for point in extrema_fenetre if point["type_extremum"] == "min"]
            extrema_max = [point for point in extrema_fenetre if point["type_extremum"] == "max"]

            temps_centres = [detail["temps_centre_s"] for detail in details_fenetre]
            env_min = [detail["enveloppe_min_V"] for detail in details_fenetre]
            env_max = [detail["enveloppe_max_V"] for detail in details_fenetre]
            dc = [detail["dc_V"] for detail in details_fenetre]
            ac = [detail["ac_V"] for detail in details_fenetre]

            ax.plot(temps, tensions, color="black", linewidth=0.8, alpha=0.5, label="Signal brut")
            ax.plot(temps_centres, env_min, color="tab:blue", linewidth=1.6, label="Tendance min")
            ax.plot(temps_centres, env_max, color="tab:red", linewidth=1.6, label="Tendance max")
            ax.plot(temps_centres, dc, color="tab:green", linewidth=1.8, label="DC")
            ax.scatter(
                [point["temps_s"] for point in extrema_min],
                [point["valeur_V"] for point in extrema_min],
                color="tab:blue",
                s=24,
                marker="v",
                label="Min detectes",
            )
            ax.scatter(
                [point["temps_s"] for point in extrema_max],
                [point["valeur_V"] for point in extrema_max],
                color="tab:red",
                s=24,
                marker="^",
                label="Max detectes",
            )

            ax_ac = ax.twinx()
            ax_ac.plot(temps_centres, ac, color="tab:orange", linewidth=1.8, label="AC")
            ax_ac.set_ylabel("AC (V)", color="tab:orange")
            ax_ac.tick_params(axis="y", colors="tab:orange")

            handles_gauche, labels_gauche = ax.get_legend_handles_labels()
            handles_droite, labels_droite = ax_ac.get_legend_handles_labels()
            ax.legend(handles_gauche + handles_droite, labels_gauche + labels_droite, loc="upper right")

            ax.set_title(f"{led} - fenetre {index_global}")
            ax.set_xlabel("Temps (s)")
            ax.set_ylabel("Tension / enveloppes / DC (V)")
            ax.grid(True, alpha=0.25)

        fig.tight_layout()
        plt.show()

def main():
    taille_sous_fenetre_s, taille_lissage_enveloppe = resoudre_parametres_enveloppe()

    if (
        DUREE_LED <= 0
        or DUREE_PAUSE < 0
        or taille_sous_fenetre_s <= 0
        or not 0 < FRACTION_MIN_FENETRE_COMPLETE <= 1
        or taille_lissage_enveloppe <= 0
        or FRACTION_LISSAGE_SIGNAUX <= 0
        or FRACTION_DISTANCE_MIN_EXTREMA <= 0
        or MARGE_BORD_FENETRE_S < 0
        or (2 * MARGE_BORD_FENETRE_S) >= DUREE_LED
    ):
        raise ValueError("Les durees doivent etre positives, avec une pause >= 0.")

    csv_path = Path(CSV_PATH)
    lignes = lire_csv_moku(csv_path)
    lignes_annotees, groupes = decouper_donnees(
        lignes,
        duree_led=DUREE_LED,
        duree_pause=DUREE_PAUSE,
        debut_cycle=DEBUT_CYCLE,
    )
    sorties = exporter_resultats(csv_path, lignes_annotees, groupes)
    afficher_resume(groupes, sorties)

    if ANALYSER_AC_DC:
        taille_lissage_signal, distance_min_extrema = resoudre_parametres_extrema(1000.0)
        print(
            "Parametres enveloppe: "
            f"frequence={FREQUENCE_AC_HZ:.3f} Hz, "
            f"sous-fenetre={taille_sous_fenetre_s:.3f} s, "
            f"lissage enveloppe={taille_lissage_enveloppe} points, "
            f"lissage signal~={taille_lissage_signal} points, "
            f"distance minima/maxima~={distance_min_extrema} points"
        )
        resumes_ac_dc, details_ac_dc, extrema_ac_dc = analyser_ac_dc_par_led(
            lignes_annotees,
            taille_sous_fenetre_s,
            taille_lissage_enveloppe,
            DUREE_LED,
            FRACTION_MIN_FENETRE_COMPLETE,
        )
        resumes_ac_dc = ajouter_spo2_aux_resumes(resumes_ac_dc)
        sorties_ac_dc = exporter_analyse_ac_dc(csv_path, resumes_ac_dc, details_ac_dc, extrema_ac_dc)
        afficher_resume_ac_dc(resumes_ac_dc, sorties_ac_dc)

        if AFFICHER_TENDANCES_AC_DC:
            tracer_tendances_ac_dc(
                lignes_annotees,
                details_ac_dc,
                extrema_ac_dc,
                DUREE_LED,
                FRACTION_MIN_FENETRE_COMPLETE,
            )

    if AFFICHER_GRAPHIQUE:
        tracer_donnees(lignes_annotees, csv_path)


if __name__ == "__main__":
    main()
