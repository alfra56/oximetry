import argparse
import csv
import math
from pathlib import Path


def lire_csv_moku(path):
    temps = []
    tensions = []

    with open(path, "r", encoding="utf-8", newline="") as f:
        for line in f:
            if line.startswith("%"):
                continue

            row = next(csv.reader([line]))
            if len(row) < 2:
                continue

            temps.append(float(row[0].strip()))
            tensions.append(float(row[1].strip()))

    if len(temps) < 2:
        raise ValueError(f"Données insuffisantes dans {path}")

    return temps, tensions


def moving_average(signal, window_size):
    if window_size <= 1:
        return signal[:]

    prefix = [0.0]
    for value in signal:
        prefix.append(prefix[-1] + value)

    half_window = window_size // 2
    n = len(signal)
    filtered = [0.0] * n

    for i in range(n):
        start = max(0, i - half_window)
        end = min(n, i + half_window + 1)
        filtered[i] = (prefix[end] - prefix[start]) / (end - start)

    return filtered


def moyenne(signal):
    return sum(signal) / len(signal)


def ecart_type(signal):
    mu = moyenne(signal)
    variance = sum((x - mu) ** 2 for x in signal) / len(signal)
    return math.sqrt(variance)


def estimer_bpm_freq(temps, signal_filtre, bpm_min=40, bpm_max=180):
    meilleure_bpm = None
    meilleure_magnitude = -1.0

    for bpm in range(bpm_min, bpm_max + 1):
        frequence = bpm / 60.0
        omega = 2.0 * math.pi * frequence
        somme_cos = 0.0
        somme_sin = 0.0

        for t, x in zip(temps, signal_filtre):
            angle = omega * t
            somme_cos += x * math.cos(angle)
            somme_sin += x * math.sin(angle)

        magnitude = math.hypot(somme_cos, somme_sin)
        if magnitude > meilleure_magnitude:
            meilleure_magnitude = magnitude
            meilleure_bpm = bpm

    return meilleure_bpm, meilleure_magnitude


def detecter_pics(signal_filtre, fs, facteur_seuil=0.35, distance_min_s=0.35):
    mu = moyenne(signal_filtre)
    sigma = ecart_type(signal_filtre)
    seuil = mu + facteur_seuil * sigma
    distance_min = max(1, int(distance_min_s * fs))

    pics = []
    dernier_pic = -10**9

    for i in range(1, len(signal_filtre) - 1):
        if signal_filtre[i] <= seuil:
            continue
        if signal_filtre[i] <= signal_filtre[i - 1]:
            continue
        if signal_filtre[i] < signal_filtre[i + 1]:
            continue
        if i - dernier_pic < distance_min:
            continue

        pics.append(i)
        dernier_pic = i

    return pics, seuil


def calculer_bpm_depuis_pics(pics, fs):
    if len(pics) < 2:
        return None

    intervalles = [(pics[i + 1] - pics[i]) / fs for i in range(len(pics) - 1)]
    intervalle_moyen = sum(intervalles) / len(intervalles)

    if intervalle_moyen <= 0:
        return None

    return 60.0 / intervalle_moyen


def calculer_rythme_en_fonction_du_temps(temps, pics, fs):
    if len(pics) < 2:
        return [], []

    temps_rythme = []
    rythme_temps = []

    for i in range(len(pics) - 1):
        intervalle = (pics[i + 1] - pics[i]) / fs
        if intervalle <= 0:
            continue

        rythme = 60.0 / intervalle
        temps_milieu = 0.5 * (temps[pics[i]] + temps[pics[i + 1]])

        temps_rythme.append(temps_milieu)
        rythme_temps.append(rythme)

    return temps_rythme, rythme_temps


def analyser_frequence_cardiaque(path):
    temps, tensions = lire_csv_moku(path)
    dt = temps[1] - temps[0]
    fs = 1.0 / dt

    # Retire la dérive lente et lisse la composante rapide pour isoler l'enveloppe cardiaque.
    baseline = moving_average(tensions, max(3, int(fs * 0.7)))
    signal_detend = [x - b for x, b in zip(tensions, baseline)]
    signal_filtre = moving_average(signal_detend, max(3, int(fs * 0.12)))

    # La respiration évolue plus lentement que le signal cardiaque.
    baseline_tres_lente = moving_average(tensions, max(3, int(fs * 4.0)))
    respiration_brute = [x - b for x, b in zip(tensions, baseline_tres_lente)]
    signal_resp = moving_average(respiration_brute, max(3, int(fs * 2.0)))

    bpm_freq, magnitude = estimer_bpm_freq(temps, signal_filtre, bpm_min=40, bpm_max=180)
    pics, seuil = detecter_pics(signal_filtre, fs)
    bpm_pics = calculer_bpm_depuis_pics(pics, fs)
    temps_bpm, bpm_temps = calculer_rythme_en_fonction_du_temps(temps, pics, fs)

    rpm_freq, magnitude_resp = estimer_bpm_freq(temps, signal_resp, bpm_min=6, bpm_max=30)
    pics_resp, seuil_resp = detecter_pics(
        signal_resp,
        fs,
        facteur_seuil=0.3,
        distance_min_s=5.5
    )
    rpm_pics = calculer_bpm_depuis_pics(pics_resp, fs)
    temps_rpm, rpm_temps = calculer_rythme_en_fonction_du_temps(temps, pics_resp, fs)

    return {
        "temps": temps,
        "tensions": tensions,
        "signal_filtre": signal_filtre,
        "signal_resp": signal_resp,
        "fs": fs,
        "dt": dt,
        "bpm_freq": bpm_freq,
        "magnitude_freq": magnitude,
        "pics": pics,
        "seuil": seuil,
        "bpm_pics": bpm_pics,
        "temps_bpm": temps_bpm,
        "bpm_temps": bpm_temps,
        "rpm_freq": rpm_freq,
        "magnitude_resp": magnitude_resp,
        "pics_resp": pics_resp,
        "seuil_resp": seuil_resp,
        "rpm_pics": rpm_pics,
        "temps_rpm": temps_rpm,
        "rpm_temps": rpm_temps,
    }


def tracer_resultats(resultats):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib n'est pas installé : graphiques ignorés.")
        return

    temps = resultats["temps"]
    tensions = resultats["tensions"]
    signal_filtre = resultats["signal_filtre"]
    signal_resp = resultats["signal_resp"]
    pics = resultats["pics"]
    seuil = resultats["seuil"]
    temps_bpm = resultats["temps_bpm"]
    bpm_temps = resultats["bpm_temps"]
    pics_resp = resultats["pics_resp"]
    seuil_resp = resultats["seuil_resp"]
    temps_rpm = resultats["temps_rpm"]
    rpm_temps = resultats["rpm_temps"]

    fig, ax1 = plt.subplots(figsize=(10, 5))
    ax1.plot(temps, tensions, label="tension brute", alpha=0.5)
    ax1.plot(temps, signal_filtre, label="signal cardiaque filtré", linewidth=1.5)
    ax1.plot(temps, signal_resp, label="signal respiratoire filtré", linewidth=1.5, alpha=0.9)
    ax1.axhline(seuil, linestyle="--", label="seuil cardiaque")
    ax1.axhline(seuil_resp, linestyle=":", label="seuil respiratoire")

    if pics:
        ax1.plot(
            [temps[i] for i in pics],
            [signal_filtre[i] for i in pics],
            "ro",
            label="pics détectés"
        )

    if pics_resp:
        ax1.plot(
            [temps[i] for i in pics_resp],
            [signal_resp[i] for i in pics_resp],
            "o",
            color="tab:orange",
            label="pics respiratoires"
        )

    ax1.set_xlabel("Temps (s)")
    ax1.set_ylabel("Tension (V)")
    ax1.set_title("Tension brute, rythme cardiaque et rythme respiratoire")
    ax1.grid(True)

    ax2 = ax1.twinx()
    if temps_bpm:
        ax2.plot(
            temps_bpm,
            bpm_temps,
            color="tab:green",
            linewidth=2,
            marker="o",
            markersize=4,
            label="fréquence cardiaque (bpm)"
        )
    if temps_rpm:
        ax2.plot(
            temps_rpm,
            rpm_temps,
            color="tab:orange",
            linewidth=2,
            marker="s",
            markersize=4,
            label="fréquence respiratoire (rpm)"
        )
    ax2.set_ylabel("Rythmes (par minute)")

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper right")

    fig.tight_layout()
    plt.show()


def main():
    parser = argparse.ArgumentParser(
        description="Analyse un CSV Moku et estime la fréquence cardiaque à partir de la tension."
    )
    parser.add_argument(
        "fichier",
        nargs="?",
        default="essai9.csv",
        help="Chemin vers le fichier CSV Moku."
    )
    parser.add_argument(
        "--no-plot",
        action="store_true",
        help="N'affiche pas le graphique."
    )
    args = parser.parse_args()

    path = Path(args.fichier)
    resultats = analyser_frequence_cardiaque(path)

    print(f"Fichier analysé : {path}")
    print(f"Nombre d'échantillons : {len(resultats['temps'])}")
    print(f"Pas d'échantillonnage : {resultats['dt']:.6f} s")
    print(f"Fréquence d'échantillonnage : {resultats['fs']:.2f} Hz")
    print(f"Estimation fréquentielle : {resultats['bpm_freq']:.1f} bpm")

    if resultats["bpm_pics"] is not None:
        print(f"Estimation par pics : {resultats['bpm_pics']:.1f} bpm")
        print(f"Nombre de pics détectés : {len(resultats['pics'])}")
        print(f"Nombre de points bpm(t) : {len(resultats['bpm_temps'])}")
    else:
        print("Estimation par pics impossible : pas assez de battements détectés.")

    print(f"Estimation respiratoire fréquentielle : {resultats['rpm_freq']:.1f} rpm")
    if resultats["rpm_pics"] is not None:
        print(f"Estimation respiratoire par pics : {resultats['rpm_pics']:.1f} rpm")
        print(f"Nombre de pics respiratoires : {len(resultats['pics_resp'])}")
        print(f"Nombre de points rpm(t) : {len(resultats['rpm_temps'])}")
    else:
        print("Estimation respiratoire par pics impossible : pas assez de cycles détectés.")

    if not args.no_plot:
        tracer_resultats(resultats)


if __name__ == "__main__":
    main()
