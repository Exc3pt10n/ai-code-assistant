"""Prüfung „E-Mail mit Anhang senden“."""
from _pruefung_abap import AN, ende, lies, verlange

t = lies()
verlange(t, r"methods sende importing iv_empfaenger type string iv_betreff type string it_html type soli_tab ix_pdf type xstring "
            r"iv_dateiname type string raising zcx_rechnung_mail\.", "Die Signatur von SENDE wurde verändert")
verlange(t, r"cl_bcs=>create_persistent\(\s*\)", "cl_bcs=>create_persistent wird nicht aufgerufen")
verlange(t, r"create_document\(|create_from_text\(", "Das Dokument wird nicht angelegt")
verlange(t, r"i_type\s*=\s*['`]htm['`]", "Der Text wird nicht als HTML verschickt")
verlange(t, r"i_text\s*=\s*it_html\b", "it_html wird nicht als Text verwendet")
verlange(t, r"set_message_subject\(\s*(?:ip_subject\s*=\s*)?iv_betreff|i_subject\s*=[^=]*iv_betreff", "Der Betreff fehlt")
verlange(t, r"add_attachment\(", "Der Anhang fehlt")
verlange(t, r"i_attachment_type\s*=\s*['`](?:pdf|bin|ext)['`]", "Der Anhang hat keinen passenden Typ")
verlange(t, r"i_att_content_hex\s*=", "Der Anhang wird nicht binär übergeben")
verlange(t, r"(?:xstring_to_solix|scms_xstring_to_binary)\b[^.]*ix_pdf", "ix_pdf wird nicht umgewandelt")
verlange(t, r"i_attachment_(?:subject|filename)\s*=[^=]*iv_dateiname", "Der Dateiname fehlt")
verlange(t, r"set_document\(", "Das Dokument hängt nicht an der Mail")
verlange(t, r"create_internet_address\([^.]*iv_empfaenger", "Der Empfänger wird nicht angelegt")
verlange(t, r"add_recipient\(", "Der Empfänger fehlt an der Mail")
verlange(t, rf"set_send_immediately\(\s*{AN}\s*\)", "Die Mail geht nicht sofort hinaus")
verlange(t, r"->send\(", "send( ) wird nicht aufgerufen")
verlange(t, r"commit work", "COMMIT WORK fehlt")
if t.rfind("commit work") < t.rfind("->send("):
    ende(False, "COMMIT WORK steht vor send( )")
verlange(t, r"catch [^.]*(?:cx_bcs|cx_static_check|cx_root)", "Die Ausnahmen der BCS-Klassen werden nicht abgefangen")
verlange(t, r"raise exception (?:type|new) zcx_rechnung_mail[^.]*previous\s*=", "zcx_rechnung_mail wird nicht mit previous ausgelöst")
ende(True, "Mail mit richtigen BCS-Aufrufen")
