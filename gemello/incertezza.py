"""
Intervallo di previsione: quanto siamo incerti sui parametri di un paziente,
e quindi sulla sua curva.

- Senza livelli misurati, l'incertezza è la variabilità tra pazienti della
  Tabella 3: pazienti con le stesse caratteristiche hanno curve diverse.
- Con livelli misurati, è la distribuzione "a posteriori" dei parametri, che
  combina la variabilità tra pazienti con le misure e il loro errore. Con un
  solo prelievo resta larga; con più prelievi si stringe.

Come la calcoliamo (campionamento per importanza, "sampling importance
resampling"):
  1. troviamo la stima più probabile e la larghezza approssimata della
     distribuzione attorno a essa (dalla curvatura della funzione obiettivo);
  2. estraiamo molte coppie di parametri: metà da una distribuzione centrata
     lì (una t di Student, con code ampie), metà dalla variabilità tra pazienti
     della Tabella 3. Questa seconda metà copre i casi in cui la distribuzione
     è molto asimmetrica, per esempio con un livello non dosabile;
  3. diamo a ogni coppia un peso pari a quanto è plausibile secondo il modello
     (variabilità della Tabella 3, misure, errore residuo, metodo M3) diviso
     quanto era probabile estrarla;
  4. ne riestraiamo `n` in proporzione al peso.
Il risultato sono `n` pazienti "possibili", tutti compatibili con quello che
sappiamo. Un test confronta questo metodo con un calcolo esatto su griglia.

L'intervallo al 90% di una curva è, momento per momento, la fascia tra il 5° e
il 95° percentile delle curve dei campioni. Riguarda la concentrazione del
paziente: non include l'errore di misura di un singolo esame.
"""

from dataclasses import dataclass

import numpy as np
from scipy.stats import multivariate_normal, multivariate_t

from gemello import modello as m
from gemello import simulazione as sim
from gemello.stima import (controlla_misure, funzione_obiettivo_molti,
                           misure_secondo_articolo, stima_map)

N_CAMPIONI = 500     # pazienti "possibili" usati per l'intervallo
N_PROPOSTE = 20000   # coppie estratte prima di pesarle
SEME = 2026          # seme fisso: stessi dati -> stesso intervallo
LIVELLO = 0.90       # intervallo al 90%


@dataclass(frozen=True)
class CampioniParametri:
    """Coppie (eta_CL, eta_V1) plausibili per un paziente."""

    eta: np.ndarray                # una coppia per riga
    campioni_efficaci: float       # quante coppie "valgono" davvero dopo i pesi
    n_misure: int                  # livelli misurati usati


def _hessiana(f, x: np.ndarray, passo: float = 1e-3) -> np.ndarray:
    """Curvatura (derivate seconde) di f nel punto x, con le differenze finite."""
    e0, e1 = np.array([passo, 0.0]), np.array([0.0, passo])
    punti = np.array([x, x + e0, x - e0, x + e1, x - e1,
                      x + e0 + e1, x + e0 - e1, x - e0 + e1, x - e0 - e1])
    f0, fp0, fm0, fp1, fm1, fpp, fpm, fmp, fmm = f(punti)
    h00 = (fp0 - 2 * f0 + fm0) / passo ** 2
    h11 = (fp1 - 2 * f0 + fm1) / passo ** 2
    h01 = (fpp - fpm - fmp + fmm) / (4 * passo ** 2)
    return np.array([[h00, h01], [h01, h11]])


def campioni_parametri(paziente: m.Paziente, dosi, misure, n: int = N_CAMPIONI,
                       seme: int = SEME) -> CampioniParametri:
    """`n` coppie di parametri plausibili per questo paziente (vedi sopra)."""
    rng = np.random.default_rng(seme)
    omega = np.array([m.OMEGA_CL, m.OMEGA_V1])
    if misure:
        controlla_misure(dosi, misure)
    tenute, _ = misure_secondo_articolo(misure, dosi)
    if not tenute:  # solo la variabilità tra pazienti
        return CampioniParametri(rng.normal(0.0, omega, size=(n, 2)), float(n), 0)

    def obiettivo(etas):
        return funzione_obiettivo_molti(etas, paziente, dosi, tenute)

    stima = stima_map(paziente, dosi, tenute)
    centro = np.array([stima.eta_cl, stima.eta_v1])
    # La funzione obiettivo vale -2 ln(probabilità): la sua curvatura dà la
    # larghezza approssimata della distribuzione (covarianza = 2 / curvatura).
    try:
        covarianza = 2.0 * np.linalg.inv(_hessiana(obiettivo, centro))
        np.linalg.cholesky(covarianza)  # controlla che abbia senso
    except np.linalg.LinAlgError:
        covarianza = np.diag(omega ** 2)

    attorno_alla_stima = multivariate_t(loc=centro, shape=covarianza, df=4)
    popolazione = multivariate_normal(mean=np.zeros(2), cov=np.diag(omega ** 2))
    meta = N_PROPOSTE // 2
    etas = np.vstack([attorno_alla_stima.rvs(size=meta, random_state=rng),
                      popolazione.rvs(size=N_PROPOSTE - meta, random_state=rng)])
    # Probabilità di estrarre ogni coppia con questa miscela 50/50.
    log_proposta = np.logaddexp(attorno_alla_stima.logpdf(etas),
                                popolazione.logpdf(etas)) + np.log(0.5)
    log_peso = -0.5 * obiettivo(etas) - log_proposta
    peso = np.exp(log_peso - log_peso.max())
    peso /= peso.sum()
    scelte = rng.choice(N_PROPOSTE, size=n, replace=True, p=peso)
    return CampioniParametri(etas[scelte], float(1.0 / np.sum(peso ** 2)), len(tenute))


def concentrazioni_campioni(paziente: m.Paziente, piano, peso_kg: float,
                            eta: np.ndarray, tempi_giorni) -> np.ndarray:
    """Concentrazioni (campioni x tempi) per tutte le coppie di parametri."""
    tipici = m.parametri_tipici(paziente)
    return sim.concentrazione_molti(tempi_giorni, tipici.CL * np.exp(eta[:, 0]),
                                    tipici.V1 * np.exp(eta[:, 1]), tipici.V2, tipici.Q,
                                    piano.dosi(peso_kg))


def intervallo(paziente: m.Paziente, piano, peso_kg: float, eta: np.ndarray,
               tempi_giorni, livello: float = LIVELLO) -> tuple[np.ndarray, np.ndarray]:
    """Limiti inferiore e superiore dell'intervallo, momento per momento."""
    c = concentrazioni_campioni(paziente, piano, peso_kg, eta, tempi_giorni)
    coda = (1 - livello) / 2 * 100
    basso, alto = np.percentile(c, [coda, 100 - coda], axis=0)
    return basso, alto
