"use strict";
// Nach dem Mergen einen neuen Chat mit Kurzfassung anbieten. Gesehen 29.12.2026: Ein Chat lief zwei Tage über viele Aufgaben, und das
// Modell las bei jedem Schritt alles noch einmal mit. Der Rat in der Leiste kommt erst bei 80 % Füllung, bei Cloud-Modellen also spät.

const UEB_AB = 40000;            // Token; darunter lohnt der Wechsel nicht, außer das Gedächtnis ist schon halb voll
let uebZeile = null, uebLaeuft = false;

function gemergtMerken(nr) {
  const t = [...turns.values()].pop();
  if (t && t.gemergt !== nr) { t.gemergt = nr; zeigeNeuerChat(); }
}

// Zeile im Kasten am Auftragsende, solange kein neuer Auftrag begonnen hat
function zeigeNeuerChat() {
  if (uebLaeuft) return;
  const t = [...turns.values()].pop(), cx = ctxState();
  const da = !!(S && !busy && !lesen && inProject() && t && t.gemergt && cx.used && (cx.used >= UEB_AB || cx.pct >= 50));
  if (uebZeile && (!da || uebZeile.parentElement !== t.ab)) { uebZeile.remove(); uebZeile = null; }
  if (!da || uebZeile) return;
  uebZeile = el("div", "result-card info neuer-chat", `<span class="rc-icon">${ic("chat")}</span>
    <div class="rc-text"><b>${T`Pull-Request #${t.gemergt} ist zusammengeführt`}</b> <span>${T`Dieser Chat ist lang (${fmtNum(cx.used)} Token). Für die nächste Aufgabe ist ein neuer schneller und günstiger.`}</span></div>
    <div class="rc-actions"></div>`);
  const b = el("button", "btn small", T("Neuer Chat mit Kurzfassung"));
  b.title = T("Das Modell fasst das Wichtigste zusammen und nimmt es in den neuen Chat mit. Dieser Chat bleibt erhalten.");
  b.onclick = () => neuerChatMitKurzfassung(b);
  uebZeile.querySelector(".rc-actions").appendChild(b);
  abschluss(t, uebZeile);
}

async function neuerChatMitKurzfassung(b) {
  if (busy) return toast(T("Bitte warten, bis AI Code Assistant fertig ist."));
  const text = b.textContent;
  uebLaeuft = b.disabled = true;
  b.innerHTML = `<span class="step-icon run"></span> ${T("Fasst zusammen …")}`;
  try {
    await api("/api/new_chat", { kurzfassung: true });
    uebZeile = null;
    resetChat();
    await refresh();
    $("input").focus();
  } catch (e) {
    toast(e.message, 8000);
    b.disabled = false;
    b.textContent = text;
  }
  uebLaeuft = false;
}

// Erste Karte im neuen Chat: Der Nutzer sieht, was das Modell aus dem alten weiß
function uebergabeZeigen(ev) {
  const leer = $("messages").querySelector(".empty");
  if (leer) leer.remove();
  const c = el("div", "card uebergabe", `<details><summary>${ic("chevron", "chev")}<span>${ev.titel
    ? T`Kurzfassung aus „${esc(ev.titel)}“ übernommen` : T("Kurzfassung aus dem vorigen Chat übernommen")}</span></summary><div class="md">${md(ev.text)}</div></details>
    <div class="card-actions"><button type="button" class="btn small">${T("Vorigen Chat öffnen")}</button></div>`);
  c.querySelector(".card-actions button").onclick = () => openSession(ev.von);
  $("messages").appendChild(c);
}
