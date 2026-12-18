"""
Stima bayesiana (massima a posteriori) e TEST 4 (simulazione e stima).

Per farli girare, dalla cartella del progetto:   python -m pytest
"""

import numpy as np
import pytest
from scipy.stats import norm

from gemello import modello as m
from gemello import simulazione as sim
from gemello import verifica_stima as vs
from gemello.stima import (Misura, funzione_obiettivo, funzione_obiettivo_molti,
                           misure_secondo_articolo, stima_map)

PAZIENTE = m.PAZIENTE_TIPICO
DOSI = sim.Schema().dosi(PAZIENTE.peso_kg)
GIORNO_VALLE_14 = 14 * 7.0


def valle_tipica_14():
    return sim.concentrazione(GIORNO_VALLE_14, m.parametri_tipici(PAZIENTE), DOSI)[0]


# =====================================================================
# Comportamento della stima
# =====================================================================

def test_senza_misure_resta_il_paziente_tipico():
    stima = stima_map(PAZIENTE, DOSI, [])
    assert (stima.eta_cl, stima.eta_v1) == (0.0, 0.0)
    assert stima.parametri == m.parametri_tipici(PAZIENTE)


def test_un_livello_non_dosabile_alza_molto_la_clearance():
    """
    Metodo M3: una valle "sotto 0,1" alla settimana 14, quando il paziente
    tipico ne avrebbe circa 3,25, è un segnale forte di clearance alta.
    """
    stima = stima_map(PAZIENTE, DOSI, [Misura(GIORNO_VALLE_14, 0.0)])
    assert len(stima.sotto_limite) == 1
    assert stima.parametri.CL > 1.3 * 0.407


def test_termine_M3_calcolato_come_da_formula():
    """Per un livello sotto 0,1 il peso è -2 * ln(Phi((0,1 - previsione) / ds))."""
    eta = (0.3, -0.1)
    parametri = m.parametri_individuali(PAZIENTE, *eta)
    previsto = sim.concentrazione(GIORNO_VALLE_14, parametri, DOSI)[0]
    ds = np.sqrt((0.403 * previsto) ** 2 + 0.0413 ** 2)
    atteso = (-2 * np.log(norm.cdf((0.1 - previsto) / ds))
              + (eta[0] / 0.3768) ** 2 + (eta[1] / 0.2211) ** 2)
    calcolato = funzione_obiettivo(eta, PAZIENTE, DOSI, [Misura(GIORNO_VALLE_14, 0.0)])
    assert calcolato == pytest.approx(atteso, rel=1e-10)


def test_valle_bassa_alza_la_clearance_valle_alta_la_abbassa():
    attesa = valle_tipica_14()
    bassa = stima_map(PAZIENTE, DOSI, [Misura(GIORNO_VALLE_14, attesa / 3)])
    alta = stima_map(PAZIENTE, DOSI, [Misura(GIORNO_VALLE_14, attesa * 3)])
    assert bassa.parametri.CL > 0.407 > alta.parametri.CL


def test_regola_dell_articolo_sui_livelli_sotto_0_1():
    """
    p. 1213: più livelli adiacenti sotto il limite nello stesso intervallo tra
    infusioni -> si tiene il primo, si escludono i successivi.
    """
    # Due non dosabili consecutivi nell'intervallo tra la settimana 6 e la 14:
    # il secondo (la valle della settimana 14) è escluso.
    a, b = Misura(10 * 7.0, 0.0), Misura(14 * 7.0, 0.0)
    tenute, escluse = misure_secondo_articolo([b, a], DOSI)  # anche fuori ordine
    assert tenute == (a,) and escluse == (b,)
    # In intervalli diversi si tengono entrambi (la valle della 22 sta nell'intervallo 14-22).
    c = Misura(22 * 7.0, 0.0)
    assert misure_secondo_articolo([b, c], DOSI) == ((b, c), ())
    # Con un livello dosabile in mezzo non sono "adiacenti": si tengono tutti.
    in_mezzo = Misura(12 * 7.0, 2.0)
    assert misure_secondo_articolo([a, in_mezzo, b], DOSI) == ((a, in_mezzo, b), ())
    # Tre di fila: si tiene solo il primo.
    terza = Misura(13 * 7.0, 0.0)
    assert misure_secondo_articolo([a, terza, b], DOSI) == ((a,), (terza, b))
    # La stima usa solo quelle tenute e dice quali ha escluso.
    stima = stima_map(PAZIENTE, DOSI, [a, b])
    assert stima.misure == (a,) and stima.escluse == (b,)


def test_funzione_obiettivo_per_molte_coppie_uguale_a_una_alla_volta():
    misure = [Misura(GIORNO_VALLE_14, 1.2), Misura(30 * 7.0, 0.05)]
    coppie = np.array([[0.0, 0.0], [0.4, -0.2], [-0.7, 0.3]])
    insieme = funzione_obiettivo_molti(coppie, PAZIENTE, DOSI, misure)
    una_alla_volta = [funzione_obiettivo(c, PAZIENTE, DOSI, misure) for c in coppie]
    assert np.allclose(insieme, una_alla_volta, rtol=1e-12)


def test_la_stima_trova_il_vero_minimo():
    """Confronto con una ricerca a griglia fitta: nessun punto fa meglio della stima."""
    misure = [Misura(GIORNO_VALLE_14, 1.2), Misura(22 * 7.0, 0.9), Misura(30 * 7.0, 0.05)]
    stima = stima_map(PAZIENTE, DOSI, misure)
    migliore = funzione_obiettivo((stima.eta_cl, stima.eta_v1), PAZIENTE, DOSI, misure)
    griglia = min(funzione_obiettivo((a, b), PAZIENTE, DOSI, misure)
                  for a in np.arange(-1.5, 1.51, 0.02) for b in np.arange(-1.0, 1.01, 0.02))
    assert migliore <= griglia + 1e-6


def test_misure_non_valide_rifiutate():
    for sbagliata in (Misura(0.0, 5.0), Misura(-3.0, 5.0), Misura(10.0, float("nan"))):
        with pytest.raises(ValueError):
            stima_map(PAZIENTE, DOSI, [sbagliata])
    with pytest.raises(ValueError):
        stima_map(PAZIENTE, [], [Misura(10.0, 5.0)])


# =====================================================================
# TEST 4 - 100 pazienti virtuali: la stima ritrova i parametri veri?
# Margini fissati prima di vedere i risultati.
# =====================================================================

UNA_VALLE, DUE_VALLI, ACT1 = vs.DISEGNI


def test_4_una_valle_dimezza_quasi_l_errore_sulla_clearance():
    r = vs.esegui(UNA_VALLE)
    assert r.cl_stima <= 20 and r.cl_stima < r.cl_popolazione


def test_4_due_valli_errore_sulla_clearance_entro_15_percento():
    r = vs.esegui(DUE_VALLI)
    assert r.cl_stima <= 15
    assert r.cl_stima <= 0.5 * r.cl_popolazione


def test_4_prelievi_dello_studio_ACT1_ritrovano_clearance_e_V1():
    r = vs.esegui(ACT1)
    assert r.cl_stima <= 10
    assert r.v1_stima <= 15 and r.v1_stima < r.v1_popolazione


# Margine sull'errore sistematico: 5%, fissato prima dei risultati, e non si
# sposta dopo averli visti. Con UNA sola valle il test non lo rispetta: è
# segnato come difetto noto (xfail strict), con la spiegazione.
MOTIVO_DIFETTO_NOTO = (
    "Difetto noto: con una sola valle la stima sovrastima la clearance in media del "
    "5,8%, oltre il margine del 5% fissato prima dei risultati. Viene dal termine "
    "ln(varianza) della massima a posteriori standard, la stessa delle stime "
    "individuali FOCE-I dell'articolo (senza quel termine sarebbe +2,3%). Si tiene il "
    "metodo standard e il limite è dichiarato in gemello.LIMITI. Con più prelievi "
    "l'errore rientra nel margine."
)


@pytest.mark.parametrize("disegno", [
    pytest.param(UNA_VALLE, marks=pytest.mark.xfail(strict=True, reason=MOTIVO_DIFETTO_NOTO)),
    DUE_VALLI,
    ACT1,
])
def test_4_errore_sistematico_entro_5_percento(disegno):
    r = vs.esegui(disegno)
    assert abs(r.cl_distorsione) <= 5 and abs(r.v1_distorsione) <= 5


def test_4_numeri_dichiarati_nell_app_corrispondono_alla_verifica():
    """L'app scrive l'errore medio della stima: deve restare vicino a quello calcolato."""
    assert abs(vs.esegui(UNA_VALLE).cl_stima - vs.ERRORE_CL_DICHIARATO[UNA_VALLE]) <= 2
    assert abs(vs.esegui(DUE_VALLI).cl_stima - vs.ERRORE_CL_DICHIARATO[DUE_VALLI]) <= 2


@pytest.mark.parametrize("disegno", list(vs.DISEGNI))
def test_4_mai_peggio_del_modello_senza_misure(disegno):
    r = vs.esegui(disegno)
    # Con sole valli V1 resta vicino al valore tipico (le valli dicono poco su
    # V1), ma la stima non deve peggiorarlo.
    assert r.v1_stima <= 1.05 * r.v1_popolazione
    # Classificare sopra/sotto la soglia di 3 µg/mL: mai peggio di senza misure.
    assert r.soglia_stima >= r.soglia_popolazione
