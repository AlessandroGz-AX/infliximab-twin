"""
Intervallo di previsione al 90%: il campionamento dei parametri è corretto, e
l'intervallo contiene il valore vero circa 9 volte su 10.

Per farli girare, dalla cartella del progetto:   python -m pytest
"""

import numpy as np
import pytest

from gemello import incertezza as inc
from gemello import modello as m
from gemello import simulazione as sim
from gemello import verifica_stima as vs
from gemello.stima import Misura, funzione_obiettivo_molti

PAZIENTE = m.PAZIENTE_TIPICO
SCHEMA = sim.Schema()
DOSI = SCHEMA.dosi(PAZIENTE.peso_kg)
GIORNO_54 = 54 * 7.0


def test_senza_misure_i_campioni_seguono_la_variabilita_tra_pazienti():
    campioni = inc.campioni_parametri(PAZIENTE, DOSI, [], n=4000)
    assert np.mean(campioni.eta, axis=0) == pytest.approx([0.0, 0.0], abs=0.02)
    assert np.std(campioni.eta, axis=0) == pytest.approx([m.OMEGA_CL, m.OMEGA_V1], rel=0.05)


@pytest.mark.parametrize("misure", [
    [Misura(98.0, 1.2)],                      # una valle bassa
    [Misura(98.0, 0.0)],                      # una valle non dosabile (metodo M3)
    [Misura(98.0, 8.0), Misura(154.0, 5.0)],  # due valli alte
])
def test_campionamento_uguale_al_calcolo_esatto_su_griglia(misure):
    """
    Controllo indipendente: calcolo la distribuzione a posteriori su una griglia
    fitta di coppie (eta_CL, eta_V1) e confronto media e deviazione standard
    con quelle dei campioni.
    """
    eta_cl, eta_v1 = np.meshgrid(np.linspace(-2.5, 2.5, 401), np.linspace(-1.5, 1.5, 241),
                                 indexing="ij")
    coppie = np.column_stack([eta_cl.ravel(), eta_v1.ravel()])
    log_p = -0.5 * funzione_obiettivo_molti(coppie, PAZIENTE, DOSI, misure)
    p = np.exp(log_p - log_p.max())
    p /= p.sum()
    media_esatta = p @ coppie
    ds_esatta = np.sqrt(p @ (coppie - media_esatta) ** 2)

    campioni = inc.campioni_parametri(PAZIENTE, DOSI, misure, n=20000)
    assert np.mean(campioni.eta, axis=0) == pytest.approx(media_esatta, abs=0.02)
    assert np.std(campioni.eta, axis=0) == pytest.approx(ds_esatta, rel=0.06)
    assert campioni.campioni_efficaci > 0.2 * inc.N_PROPOSTE


def test_con_piu_misure_l_intervallo_si_stringe():
    def larghezza(misure):
        campioni = inc.campioni_parametri(PAZIENTE, DOSI, misure)
        basso, alto = inc.intervallo(PAZIENTE, SCHEMA, PAZIENTE.peso_kg, campioni.eta,
                                     [GIORNO_54])
        return alto[0] - basso[0]

    veri = m.parametri_individuali(PAZIENTE, 0.3, -0.1)
    giorni = vs.DISEGNI["Prelievi dello studio ACT 1 (13)"]
    tredici = [Misura(g, float(v)) for g, v in zip(giorni, sim.concentrazione(giorni, veri, DOSI))]
    assert larghezza([]) > larghezza([Misura(98.0, 1.2)]) > larghezza(tredici)


def test_la_frase_del_caso_dimostrativo_e_vera():
    """
    Caso dimostrativo: valle di 1,2 µg/mL alla settimana 14, cambio alla 14.
    La frase dell'app dice: con 10 mg/kg ogni 8 la stima più probabile scende
    sotto 3 prima di ogni infusione; con 5 mg/kg ogni 4 anche l'intervallo al
    90% resta sopra 3 dopo il cambio.
    """
    from gemello.stima import stima_map
    misure = [Misura(98.0, 1.2)]
    campioni = inc.campioni_parametri(PAZIENTE, DOSI, misure)
    piu_probabile = stima_map(PAZIENTE, DOSI, misure).parametri
    a = sim.SchemaConCambio(SCHEMA, 14, 10.0, 8.0)
    b = sim.SchemaConCambio(SCHEMA, 14, 5.0, 4.0)
    valli_a = [v for s, v in sim.concentrazioni_minime(piu_probabile, a, PAZIENTE.peso_kg) if s > 14]
    assert valli_a and all(v < 3.0 for v in valli_a)
    settimane_b = [s for s in b.settimane_dei_minimi() if s > 14]
    basso_b, _ = inc.intervallo(PAZIENTE, b, PAZIENTE.peso_kg, campioni.eta,
                                np.array(settimane_b) * 7.0)
    assert np.all(basso_b > 3.0)


def test_stessi_dati_stesso_intervallo():
    """Seme fisso: l'app non cambia l'intervallo a ogni aggiornamento della pagina."""
    a = inc.campioni_parametri(PAZIENTE, DOSI, [Misura(98.0, 1.2)])
    b = inc.campioni_parametri(PAZIENTE, DOSI, [Misura(98.0, 1.2)])
    assert np.array_equal(a.eta, b.eta)


# ---------------------------------------------------------------------
# Copertura su 100 pazienti virtuali. Margine fissato PRIMA di vedere i
# risultati: tra 82 e 97 su 100, cioè 90 ± circa 2,5 volte l'oscillazione
# casuale attesa con 100 pazienti.
# ---------------------------------------------------------------------

@pytest.mark.parametrize("disegno", [vs.SENZA_MISURE, *vs.DISEGNI])
def test_l_intervallo_al_90_contiene_il_valore_vero_circa_9_volte_su_10(disegno):
    assert 82 <= vs.copertura(disegno) <= 97
