import csv
from pathlib import Path


CSV_PATH = "essai10.csv"
DUREE_LED = 3.076
DUREE_PAUSE = 0.512
DEBUT_CYCLE = 6.441
AFFICHER_GRAPHIQUE = True
ANALYSER_AC_DC = True
FREQUENCE_AC_HZ = 1.0
FRACTION_MIN_FENETRE_COMPLETE = 0.9
AFFICHER_TENDANCES_AC_DC = True
NB_MAX_FENETRES_TRACEES_PAR_LED = 2
MARGE_BORD_FENETRE_S = 0.2
BASELINE_DUREE_S = 1.8
LISSAGE_DETEND_DUREE_S = 0.12
DISTANCE_MIN_EXTREMA_S = 0.45
TAILLE_SOUS_FENETRE_S = 0.2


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


def decouper_donnees(lignes, duree_led=3.076, duree_pause=0.512, debut_cycle=0.0):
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


def ecrire_csv_dicts(path, lignes, colonnes):
    with open(path, "w", encoding="utf-8", newline="") as fichier:
        writer = csv.DictWriter(fichier, fieldnames=colonnes)
        writer.writeheader()
        for ligne in lignes:
            writer.writerow(ligne)


def moving_average(signal, window_size):
    if window_size <= 1:
        return signal[:]

    prefix = [0.0]
    for valeur in signal:
        prefix.append(prefix[-1] + valeur)

    demi = window_size // 2
    filtre = []

    for index in range(len(signal)):
        debut = max(0, index - demi)
        fin = min(len(signal), index + demi + 1)
        filtre.append((prefix[fin] - prefix[debut]) / (fin - debut))

    return filtre


def calculer_moyenne(valeurs):
    return sum(valeurs) / len(valeurs)


def arrondir_impair(valeur):
    entier = max(1, int(round(valeur)))
    if entier % 2 == 0:
        entier += 1
    return entier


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
        if ligne["temps"] < fin:
            buffer.append(ligne)
            continue

        if buffer:
            sous_fenetres.append(buffer)

        while ligne["temps"] >= fin:
            debut = fin
            fin = debut + taille_sous_fenetre_s

        buffer = [ligne]

    if buffer:
        sous_fenetres.append(buffer)

    return sous_fenetres


def detecter_extrema_locaux(temps, signal, mode, distance_min):
    if len(signal) < 3:
        return []

    extrema = []

    for index in range(1, len(signal) - 1):
        gauche = signal[index - 1]
        centre = signal[index]
        droite = signal[index + 1]

        if mode == "max":
            est_extremum = centre >= gauche and centre >= droite and (centre > gauche or centre > droite)
            meilleur = lambda candidat, precedent: candidat["valeur"] >= precedent["valeur"]
        else:
            est_extremum = centre <= gauche and centre <= droite and (centre < gauche or centre < droite)
            meilleur = lambda candidat, precedent: candidat["valeur"] <= precedent["valeur"]

        if not est_extremum:
            continue

        candidat = {"index": index, "temps": temps[index], "valeur": centre}

        if not extrema or index - extrema[-1]["index"] >= distance_min:
            extrema.append(candidat)
            continue

        if meilleur(candidat, extrema[-1]):
            extrema[-1] = candidat

    return extrema


def etendre_extrema_aux_bords(temps, valeurs, extrema):
    if not temps:
        return []

    points = [{"temps": point["temps"], "valeur": point["valeur"]} for point in extrema]
    if not points:
        return [
            {"temps": temps[0], "valeur": valeurs[0]},
            {"temps": temps[-1], "valeur": valeurs[-1]},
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


def analyser_fenetre_led(lignes, led, index_fenetre):
    lignes_interieures = extraire_zone_interieure(lignes, MARGE_BORD_FENETRE_S)
    if len(lignes_interieures) < 3:
        return None, [], []

    temps = [ligne["temps"] for ligne in lignes_interieures]
    tensions = [ligne["tension"] for ligne in lignes_interieures]
    dt = temps[1] - temps[0]
    fs = 1.0 / dt

    fenetre_baseline = max(3, arrondir_impair(BASELINE_DUREE_S * fs))
    fenetre_lissage = max(3, arrondir_impair(LISSAGE_DETEND_DUREE_S * fs))
    distance_min = max(1, int(round(DISTANCE_MIN_EXTREMA_S * fs)))

    baseline = moving_average(tensions, fenetre_baseline)
    signal_detend = [x - b for x, b in zip(tensions, baseline)]
    signal_filtre = moving_average(signal_detend, fenetre_lissage)

    maxima = detecter_extrema_locaux(temps, signal_filtre, "max", distance_min)
    minima = detecter_extrema_locaux(temps, signal_filtre, "min", distance_min)

    maxima = etendre_extrema_aux_bords(temps, signal_filtre, maxima)
    minima = etendre_extrema_aux_bords(temps, signal_filtre, minima)

    sous_fenetres = decouper_en_sous_fenetres(lignes_interieures, TAILLE_SOUS_FENETRE_S)
    temps_centres = [0.5 * (bloc[0]["temps"] + bloc[-1]["temps"]) for bloc in sous_fenetres]
    enveloppe_max_detend = interpoler_valeurs(maxima, temps_centres)
    enveloppe_min_detend = interpoler_valeurs(minima, temps_centres)
    baseline_centres = interpoler_valeurs(
        [{"temps": t, "valeur": b} for t, b in zip(temps, baseline)],
        temps_centres,
    )

    details = []
    for index_sous_fenetre, (bloc, base, env_min_detend, env_max_detend) in enumerate(
        zip(sous_fenetres, baseline_centres, enveloppe_min_detend, enveloppe_max_detend),
        start=1,
    ):
        env_min = base + env_min_detend
        env_max = base + env_max_detend
        dc = base
        ac = env_max_detend - env_min_detend
        details.append(
            {
                "led": led,
                "fenetre_index": index_fenetre,
                "sous_fenetre_index": index_sous_fenetre,
                "temps_debut_s": bloc[0]["temps"],
                "temps_fin_s": bloc[-1]["temps"],
                "temps_centre_s": 0.5 * (bloc[0]["temps"] + bloc[-1]["temps"]),
                "baseline_V": base,
                "enveloppe_min_V": env_min,
                "enveloppe_max_V": env_max,
                "dc_V": dc,
                "ac_V": ac,
            }
        )

    resume = {
        "led": led,
        "fenetre_index": index_fenetre,
        "temps_debut_s": lignes_interieures[0]["temps"],
        "temps_fin_s": lignes_interieures[-1]["temps"],
        "duree_s": lignes_interieures[-1]["temps"] - lignes_interieures[0]["temps"],
        "nb_points": len(lignes_interieures),
        "nb_sous_fenetres": len(details),
        "dc_moyen_V": calculer_moyenne([detail["dc_V"] for detail in details]),
        "ac_moyen_V": calculer_moyenne([detail["ac_V"] for detail in details]),
        "ac_sur_dc": (
            calculer_moyenne([detail["ac_V"] for detail in details])
            / calculer_moyenne([detail["dc_V"] for detail in details])
        ),
    }

    extrema = []
    for point in minima:
        extrema.append(
            {
                "led": led,
                "fenetre_index": index_fenetre,
                "type_extremum": "min",
                "temps_s": point["temps"],
                "valeur_detend_V": point["valeur"],
            }
        )
    for point in maxima:
        extrema.append(
            {
                "led": led,
                "fenetre_index": index_fenetre,
                "type_extremum": "max",
                "temps_s": point["temps"],
                "valeur_detend_V": point["valeur"],
            }
        )

    return resume, details, extrema


def analyser_ac_dc_par_led(lignes_annotees):
    fenetres_led = construire_fenetres_led(
        lignes_annotees,
        DUREE_LED,
        FRACTION_MIN_FENETRE_COMPLETE,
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
            )
            if resume is not None:
                resumes.append(resume)
                details.extend(details_fenetre)
                extrema.extend(extrema_fenetre)

    return resumes, details, extrema


def exporter_analyse_ac_dc(fichier_entree, resumes, details, extrema):
    base = fichier_entree.with_suffix("")
    resume_path = base.with_name(f"{base.name}_hr2_resume.csv")
    details_path = base.with_name(f"{base.name}_hr2_details.csv")
    extrema_path = base.with_name(f"{base.name}_hr2_extrema.csv")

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
            "dc_moyen_V",
            "ac_moyen_V",
            "ac_sur_dc",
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
            "baseline_V",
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
            "valeur_detend_V",
        ],
    )

    return {
        "resume": resume_path,
        "details": details_path,
        "extrema": extrema_path,
    }


def afficher_resume(groupes, sorties):
    print("Decoupage termine.")
    for nom_segment in ("Led1", "Led2", "no light"):
        print(f"- {nom_segment}: {len(groupes[nom_segment])} echantillons -> {sorties[nom_segment]}")
    print(f"- CSV annote complet -> {sorties['all']}")


def afficher_resume_ac_dc(resumes, sorties):
    print("Analyse AC/DC methode HR2 terminee.")
    for led in ("Led1", "Led2"):
        resumes_led = [ligne for ligne in resumes if ligne["led"] == led]
        if not resumes_led:
            print(f"- {led}: aucune fenetre analysee")
            continue
        dc_moyen = calculer_moyenne([ligne["dc_moyen_V"] for ligne in resumes_led])
        ac_moyen = calculer_moyenne([ligne["ac_moyen_V"] for ligne in resumes_led])
        print(
            f"- {led}: {len(resumes_led)} fenetres, "
            f"DC moyen={dc_moyen:.6f} V, AC moyen={ac_moyen:.6f} V"
        )
    print(f"- Resume HR2 -> {sorties['resume']}")
    print(f"- Detail HR2 -> {sorties['details']}")
    print(f"- Extrema HR2 -> {sorties['extrema']}")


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
        ax.scatter(temps_segment, tensions_segment, s=4, color=couleurs[segment], label=segment)

    ax.set_title(f"Signal de {csv_path.name}")
    ax.set_xlabel("Temps (s)")
    ax.set_ylabel("Tension (V)")
    ax.legend()
    ax.grid(True, alpha=0.25)
    fig.tight_layout()
    plt.show()


def tracer_tendances_ac_dc(lignes_annotees, details_ac_dc, extrema_ac_dc):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib n'est pas installe : graphique des tendances ignore.")
        return

    fenetres_led = construire_fenetres_led(
        lignes_annotees,
        DUREE_LED,
        FRACTION_MIN_FENETRE_COMPLETE,
    )

    for led in ("Led1", "Led2"):
        fenetres = fenetres_led[led][:NB_MAX_FENETRES_TRACEES_PAR_LED]
        if not fenetres:
            continue

        fig, axes = plt.subplots(len(fenetres), 1, figsize=(12, 4 * len(fenetres)), squeeze=False)
        axes = [ligne_axes[0] for ligne_axes in axes]

        for index_global, (ax, fenetre) in enumerate(zip(axes, fenetres), start=1):
            temps = [ligne["temps"] for ligne in fenetre]
            tensions = [ligne["tension"] for ligne in fenetre]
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

            temps_centres = [detail["temps_centre_s"] for detail in details_fenetre]
            baseline = [detail["baseline_V"] for detail in details_fenetre]
            env_min = [detail["enveloppe_min_V"] for detail in details_fenetre]
            env_max = [detail["enveloppe_max_V"] for detail in details_fenetre]
            dc = [detail["dc_V"] for detail in details_fenetre]
            ac = [detail["ac_V"] for detail in details_fenetre]

            ax.plot(temps, tensions, color="black", linewidth=0.8, alpha=0.5, label="Signal brut")
            ax.plot(temps_centres, baseline, color="tab:purple", linewidth=1.6, label="Baseline lente")
            ax.plot(temps_centres, env_min, color="tab:blue", linewidth=1.6, label="Tendance min")
            ax.plot(temps_centres, env_max, color="tab:red", linewidth=1.6, label="Tendance max")
            ax.plot(temps_centres, dc, color="tab:green", linewidth=1.8, label="DC")

            extrema_min = [point for point in extrema_fenetre if point["type_extremum"] == "min"]
            extrema_max = [point for point in extrema_fenetre if point["type_extremum"] == "max"]
            ax.scatter(
                [point["temps_s"] for point in extrema_min],
                [interpoler_valeurs([{"temps": detail["temps_centre_s"], "valeur": detail["baseline_V"]} for detail in details_fenetre], [point["temps_s"]])[0] + point["valeur_detend_V"] for point in extrema_min],
                color="tab:blue",
                s=24,
                marker="v",
                label="Min detectes",
            )
            ax.scatter(
                [point["temps_s"] for point in extrema_max],
                [interpoler_valeurs([{"temps": detail["temps_centre_s"], "valeur": detail["baseline_V"]} for detail in details_fenetre], [point["temps_s"]])[0] + point["valeur_detend_V"] for point in extrema_max],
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
            ax.set_title(f"{led} - fenetre {index_global} - methode HR2")
            ax.set_xlabel("Temps (s)")
            ax.set_ylabel("Tension / enveloppes / DC (V)")
            ax.grid(True, alpha=0.25)

        fig.tight_layout()
        plt.show()


def main():
    if (
        DUREE_LED <= 0
        or DUREE_PAUSE < 0
        or FREQUENCE_AC_HZ <= 0
        or not 0 < FRACTION_MIN_FENETRE_COMPLETE <= 1
        or MARGE_BORD_FENETRE_S < 0
        or (2 * MARGE_BORD_FENETRE_S) >= DUREE_LED
        or BASELINE_DUREE_S <= 0
        or LISSAGE_DETEND_DUREE_S <= 0
        or DISTANCE_MIN_EXTREMA_S <= 0
        or TAILLE_SOUS_FENETRE_S <= 0
    ):
        raise ValueError("Parametres invalides.")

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
        print(
            "Parametres HR2: "
            f"baseline={BASELINE_DUREE_S:.3f} s, "
            f"lissage_detend={LISSAGE_DETEND_DUREE_S:.3f} s, "
            f"distance_min_extrema={DISTANCE_MIN_EXTREMA_S:.3f} s, "
            f"sous-fenetre={TAILLE_SOUS_FENETRE_S:.3f} s"
        )
        resumes_ac_dc, details_ac_dc, extrema_ac_dc = analyser_ac_dc_par_led(lignes_annotees)
        sorties_ac_dc = exporter_analyse_ac_dc(csv_path, resumes_ac_dc, details_ac_dc, extrema_ac_dc)
        afficher_resume_ac_dc(resumes_ac_dc, sorties_ac_dc)

        if AFFICHER_TENDANCES_AC_DC:
            tracer_tendances_ac_dc(lignes_annotees, details_ac_dc, extrema_ac_dc)

    if AFFICHER_GRAPHIQUE:
        tracer_donnees(lignes_annotees, csv_path)


if __name__ == "__main__":
    main()
