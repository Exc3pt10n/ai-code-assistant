"""Prüfung „Liste als ALV anzeigen“."""
from _pruefung_abap import AN, ende, lies, spalte, verboten, verlange

t = lies()
verboten(t, r"\bwrite\s*(?::|/|\w)", "Die Liste wird noch mit WRITE ausgegeben")
verlange(t, r"cl_salv_table=>factory\(", "cl_salv_table=>factory wird nicht aufgerufen")
verlange(t, r"t_table\s*=\s*ct_umsaetze\b", "Der ALV zeigt nicht ct_umsaetze an")
verlange(t, rf"->set_all\(\s*(?:{AN})?\s*\)", "Es fehlen alle Standardfunktionen (set_all)")
verlange(t, rf"->set_striped_pattern\(\s*{AN}\s*\)", "Das Streifenmuster fehlt")
verlange(t, r"->set_list_header\(\s*(?:value\s*=\s*)?(?:conv \w+\(\s*)?['`|]umsatz je kunde['`|]", "Die Überschrift „Umsatz je Kunde“ fehlt")
verlange(t, rf"->set_optimize\(\s*(?:{AN})?\s*\)", "Die Spaltenbreiten sind nicht optimiert")
verlange(t, rf"{spalte(t, 'mandt')}->set_technical\(\s*(?:{AN})?\s*\)", "MANDT ist nicht als technische Spalte ausgeblendet")
verlange(t, r"->add_aggregation\(\s*(?:columnname\s*=\s*)?'umsatz'", "UMSATZ wird nicht summiert")
verlange(t, r"->add_sort\(\s*(?:columnname\s*=\s*)?'name'", "Nach NAME wird nicht sortiert")
verboten(t, r"add_sort\([^)]*sort_down", "NAME ist absteigend sortiert")
verlange(t, r"->display\(\s*\)", "display( ) fehlt")
if not (all(k in t for k in ("cx_salv_msg", "cx_salv_not_found", "cx_salv_data_error", "cx_salv_existing"))
        or any(f"catch {k}" in t for k in ("cx_root", "cx_static_check"))
        or "cx_salv_error" in t):
    ende(False, "Nicht alle Ausnahmen der SALV-Klassen werden abgefangen")
verlange(t, r"message\b[^.]*(?:\.[^. ][^.]*)*\btype\s+'i'", "Die Ausnahme wird nicht als Meldung vom Typ I ausgegeben")
verlange(t, r"name = 'celik ag'\s+umsatz = '2210.75'", "Die Methode LIES wurde verändert")
ende(True, "ALV-Liste mit richtigen SALV-Aufrufen")
