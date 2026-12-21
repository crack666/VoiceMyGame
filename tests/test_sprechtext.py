"""Umschrift fuer Pocket (Issue #42): Zahlen als Woerter, „…“ als drei Punkte."""
import pytest

from vorleser.sprechtext import sprechtext, zahlwort


@pytest.mark.parametrize("n, wort", [
    (0, "null"), (1, "eins"), (7, "sieben"), (12, "zwölf"), (16, "sechzehn"), (17, "siebzehn"), (20, "zwanzig"),
    (21, "einundzwanzig"), (30, "dreißig"), (66, "sechsundsechzig"), (77, "siebenundsiebzig"), (100, "einhundert"),
    (101, "einhunderteins"), (350, "dreihundertfünfzig"), (999, "neunhundertneunundneunzig"), (1000, "eintausend"),
    (2021, "zweitausendeinundzwanzig"), (21000, "einundzwanzigtausend"), (101000, "einhunderteintausend"),
    (999999, "neunhundertneunundneunzigtausendneunhundertneunundneunzig"),
])
def test_zahlwort(n, wort):
    assert zahlwort(n) == wort


@pytest.mark.parametrize("text, gesprochen", [
    ("Wie ich sehe, besitzt du bereits 7 Symbole...", "Wie ich sehe, besitzt du bereits sieben Symbole..."),
    ("Sie enthält bereits 20 Bomben!", "Sie enthält bereits zwanzig Bomben!"),
    ("Das macht 1.250 Rubine.", "Das macht eintausendzweihundertfünfzig Rubine."),
    ("Du hast 1 Herz.", "Du hast ein Herz."),
    ("Es fehlt nur noch 1.", "Es fehlt nur noch eins."),
    ("Noch 50% Energie, 1,5 Meter.", "Noch fünfzig Prozent Energie, eins Komma fünf Meter."),
    ("Einen… gruseligen Hinweis?", "Einen, gruseligen Hinweis?"),
    ("Also... ich... weiß nicht so recht...", "Also, ich, weiß nicht so recht..."),
    ("Noch nicht…", "Noch nicht..."),
])
def test_umschrift(text, gesprochen):
    assert sprechtext(text) == gesprochen


@pytest.mark.parametrize("text", ["Ein 3D-Bild.", "Um 10.30 Uhr.", "3/10 Sterne", "Route C3", "12345678 Punkte", "Hallo!",
                                  "Du hast 1.000.000 Rubine!",
                                  "Das ist... Ganondorf!", "...Was war das?"])
def test_bleibt_wie_es_ist(text):
    assert sprechtext(text) == text
