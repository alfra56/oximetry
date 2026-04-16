import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from pathlib import Path
from scipy.fft import rfft, irfft, rfftfreq
from datetime import datetime

def lire_spectre_thorlabs(fichier):
    with open(fichier, "r", encoding="utf-8", errors="ignore") as f:
        lignes = f.readlines()

    start = None
    for i, ligne in enumerate(lignes):
        if "[Data]" in ligne:
            start = i + 1
            break

    if start is None:
        raise ValueError(f"Section [Data] introuvable dans {fichier}")

    df = pd.read_csv(
        fichier,
        sep=";",
        skiprows=start,
        header=None,
        engine="python"
    )

    df = df.iloc[:, :2].copy()
    df.columns = ["lambda_nm", "intensity"]

    df["lambda_nm"] = pd.to_numeric(
        df["lambda_nm"].astype(str).str.replace(",", ".").str.strip(),
        errors="coerce"
    )
    df["intensity"] = pd.to_numeric(
        df["intensity"].astype(str).str.replace(",", ".").str.strip(),
        errors="coerce"
    )

    df = df.dropna()

    return df["lambda_nm"].to_numpy(), df["intensity"].to_numpy()


def extraire_timestamp_fichier(fichier):
    nom = fichier.stem
    if not nom.startswith("r"):
        raise ValueError(f"Nom de fichier inattendu : {fichier.name}")

    try:
        return datetime.strptime(nom[1:], "%Y%m%d_%H_%M_%S_%f")
    except ValueError as exc:
        raise ValueError(f"Impossible d'extraire le timestamp depuis {fichier.name}") from exc


def extraire_intensite_autour_de_lambda(lambda_nm, intensity, cible=700.0, fenetre=1.0):
    """
    Moyenne l'intensité dans [cible-fenetre, cible+fenetre].
    Si aucune valeur n'est dans la fenêtre, prend le point le plus proche.
    """
    mask = (lambda_nm >= cible - fenetre) & (lambda_nm <= cible + fenetre)

    if np.any(mask):
        return np.mean(lambda_nm[mask]), np.mean(intensity[mask])
    else:
        idx = np.argmin(np.abs(lambda_nm - cible))
        return lambda_nm[idx], intensity[idx]


# =========================
# PARAMÈTRES
# =========================
folder = Path(r"Essai1")
lambda_cible = 700  # nm
fenetre_nm = 1.0    # moyenne entre 699 et 701 nm
fc = 1.5            # fréquence de coupure du filtre passe-bas en Hz

# =========================
# LECTURE DES FICHIERS
# =========================
fichiers = sorted(folder.glob("*.csv"))

if not fichiers:
    raise ValueError(f"Aucun fichier CSV trouvé dans {folder}")

temps = []
intensites = []
lambdas_utilisees = []
timestamps = []

for fichier in fichiers:
    lambda_nm, intensity = lire_spectre_thorlabs(fichier)
    lambda_reelle, I = extraire_intensite_autour_de_lambda(
        lambda_nm, intensity,
        cible=lambda_cible,
        fenetre=fenetre_nm
    )

    intensites.append(I)
    lambdas_utilisees.append(lambda_reelle)
    timestamps.append(extraire_timestamp_fichier(fichier))

temps = np.array(
    [(timestamp - timestamps[0]).total_seconds() for timestamp in timestamps],
    dtype=float
)
intensites = np.array(intensites)
lambdas_utilisees = np.array(lambdas_utilisees)

if len(temps) < 2:
    raise ValueError("Au moins deux fichiers sont nécessaires pour calculer une FFT")

dt_reels = np.diff(temps)
dt_moyen = float(np.mean(dt_reels))
dt_median = float(np.median(dt_reels))

# La FFT et le filtrage fréquentiel supposent un échantillonnage régulier.
# On interpole donc le signal sur une grille uniforme dérivée des timestamps réels.
temps_regulier = np.arange(len(temps), dtype=float) * dt_median
intensites_regulieres = np.interp(temps_regulier, temps, intensites)

# =========================
# FFT
# =========================
signal = intensites_regulieres - np.mean(intensites_regulieres)
N = len(signal)
freqs = rfftfreq(N, d=dt_median)
fft_vals = rfft(signal)
fft_amp = np.abs(fft_vals)

# ignorer la fréquence 0 pour trouver le pic dominant
if len(fft_amp) > 1:
    idx_max = np.argmax(fft_amp[1:]) + 1
    freq_dominante = freqs[idx_max]
    periode_dominante = 1 / freq_dominante if freq_dominante != 0 else np.inf
else:
    freq_dominante = 0
    periode_dominante = np.inf

# ======================
# FILTRE PASSE-BAS
# ======================
fft_filtre = fft_vals.copy()
fft_filtre[freqs > fc] = 0

# reconstruction du signal filtré
signal_filtre = irfft(fft_filtre, n=N)

print(f"Nombre de fichiers analysés : {N}")
print(f"Longueur d'onde moyenne utilisée : {np.mean(lambdas_utilisees):.4f} nm")
print(f"Pas moyen entre fichiers : {dt_moyen:.6f} s")
print(f"Pas médian entre fichiers : {dt_median:.6f} s")
print(f"Fréquence dominante : {freq_dominante:.4f} Hz")
print(f"Période dominante : {periode_dominante:.4f} s")

# =========================
# GRAPHIQUES
# =========================
plt.figure(figsize=(8, 5))
plt.plot(temps, intensites, marker="o")
plt.xlabel("Temps (s)")
plt.ylabel("Intensité à ~700 nm")
plt.title("Variation temporelle de l'intensité")
plt.grid(True)
plt.tight_layout()
plt.show()

plt.figure(figsize=(8, 5))
plt.plot(freqs, fft_amp)
plt.xlabel("Fréquence (Hz)")
plt.ylabel("Amplitude")
plt.title("FFT de l'intensité à ~700 nm")
plt.grid(True)
plt.tight_layout()
plt.show()

plt.figure(figsize=(8,5))

plt.plot(temps_regulier, signal, label="signal brut centré")
plt.plot(temps_regulier, signal_filtre, label=f"signal filtré (< {fc} Hz)", linewidth=2)

plt.xlabel("Temps (s)")
plt.ylabel("Intensité")
plt.legend()
plt.grid(True)

plt.show()

plt.figure(figsize=(8,5))

plt.plot(freqs, np.abs(fft_vals), label="FFT brute")
plt.plot(freqs, np.abs(fft_filtre), label="FFT filtrée")

plt.axvline(fc, linestyle="--", label=f"cutoff {fc} Hz")

plt.xlabel("Fréquence (Hz)")
plt.ylabel("Amplitude")
plt.legend()
plt.grid(True)

plt.show()
