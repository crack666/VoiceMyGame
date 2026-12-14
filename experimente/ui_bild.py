"""Screenshot der Web-Oberflaeche fuer die README (docs/bilder). Braucht Playwright und Edge:
    python ui_bild.py <ziel.png>   Danach in profil-editor.jpg und galerie.jpg zuschneiden.
Laedt das Zelda-Profil, ein Galeriebild auf die Leinwand und prueft die Galerie. Schaltet nichts
am TV, liest nichts vor: nur Profil- und Galerie-Endpunkte, kein /api/an."""
import sys
from playwright.sync_api import sync_playwright

ziel = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(channel="msedge", headless=True)
    s = b.new_page(viewport={"width": 1400, "height": 1000}, device_scale_factor=1)
    s.goto("http://localhost:8770/")
    s.wait_for_selector("#profilwahl option[value=zelda-totk]", state="attached")
    s.select_option("#profilwahl", "zelda-totk")
    s.wait_for_selector("#galerie figure")
    s.locator("#galerie figure img").nth(13).click()   # 20261213-231103: Frage plus Antwortliste
    s.wait_for_timeout(1500)
    s.click("#galerie-pruefen")
    s.wait_for_timeout(2500)
    # Bereich ab "Profil einrichten" bis unter die Galerie
    abschnitt = s.locator("section").nth(1)
    abschnitt.screenshot(path=ziel)
    print(s.locator("#galerie-ergebnis").inner_text())
    b.close()
