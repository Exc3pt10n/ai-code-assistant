"""Prüfung „ALV mit falschen Aufrufen“."""
from _pruefung_abap import AN, ende, lies, spalte, verlange

t = lies()
verlange(t, r"cl_salv_table=>factory\([^.]*importing\s+r_salv_table\s*=", "factory gibt r_salv_table nicht zurück")
verlange(t, r"t_table\s*=\s*mt_bestand\b", "Der ALV zeigt nicht mt_bestand an")
verlange(t, rf"->set_all\(\s*(?:{AN})?\s*\)", "Es fehlen alle Standardfunktionen (set_all)")
verlange(t, rf"->set_striped_pattern\(\s*{AN}\s*\)", "Das Streifenmuster fehlt")
verlange(t, r"->set_list_header\(\s*(?:value\s*=\s*)?(?:conv \w+\(\s*)?['`|]bestand je werk['`|]", "Die Überschrift „Bestand je Werk“ fehlt")
verlange(t, rf"{spalte(t, 'material')}->set_key\(\s*(?:{AN})?\s*\)", "MATERIAL ist keine Schlüsselspalte")
verlange(t, rf"{spalte(t, 'menge')}->set_(?:short|medium|long)_text\([^)]*freier", "MENGE hat keine eigene Überschrift")
verlange(t, r"->add_sort\([^.]*'menge'[^.]*(?:if_salv_c_sort=>sort_down|sequence\s*=\s*2\b)", "Es wird nicht absteigend nach MENGE sortiert")
verlange(t, r"set handler [^.]*bei_doppelklick[^.]*\bfor\b", "Der Doppelklick ist nicht angemeldet")
verlange(t, r"->display\(\s*\)", "display( ) fehlt")
if not ("cx_salv_msg" in t and "cx_salv_not_found" in t or "cx_salv_error" in t or "catch cx_root" in t or "catch cx_static_check" in t):
    ende(False, "Nicht alle Ausnahmen der SALV-Klassen werden abgefangen")
ende(True, "Alle Aufrufe passen zu den SALV-Klassen")
