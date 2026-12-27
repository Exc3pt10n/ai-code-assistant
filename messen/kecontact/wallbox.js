// Nachgebaute KEBA-Wallbox: spricht dasselbe UDP-Protokoll wie eine P30 (Port 7090), so weit der Adapter es benutzt.
// Sie teilt sich den Rechner mit dem Adapter: Sie lauscht nur auf der eigenen Netzadresse und antwortet an 127.0.0.1.
const dgram = require('node:dgram');
const os = require('node:os');

const adresse = () =>
    Object.values(os.networkInterfaces()).flat().find(n => n.family === 'IPv4' && !n.internal)?.address;

class Wallbox {
    constructor(ip) {
        this.ip = ip;
        this.befehle = [];
        this.angesteckt = true;
        this.frei = true; // „Enable user“
        this.strom = 0; // eingestellter Ladestrom in mA
        this.wh = 0;
    }
    laedt() {
        return this.angesteckt && this.frei && this.strom >= 6000;
    }
    async start() {
        this.s = dgram.createSocket({ type: 'udp4', reuseAddr: true });
        this.s.on('message', m => this.antworte(m.toString()));
        await new Promise((ok, nein) => this.s.once('error', nein).bind(7090, this.ip, ok));
    }
    stop() {
        this.s.close();
    }
    sende(text) {
        this.s.send(typeof text === 'string' ? text : JSON.stringify(text), 7090, '127.0.0.1');
    }
    antworte(m) {
        const [wort, a] = m.split(' ');
        if (wort !== 'report') this.befehle.push(m);
        const i = this.laedt() ? this.strom : 0;
        if (wort === 'report' && a === '1') {
            this.sende({ ID: '1', Product: 'KC-P30-EC240422-E00', Serial: '12345678', Firmware: 'P30 v 3.10.57 (240521-093236)', 'COM-module': 0, Backend: 0, timeQ: 0, 'DIP-Sw1': '0x20', 'DIP-Sw2': '0x00', Sec: 1 });
        } else if (wort === 'report' && a === '2') {
            this.sende({ ID: '2', State: this.laedt() ? 3 : this.angesteckt ? (this.frei ? 2 : 5) : 1, Error1: 0, Error2: 0, Plug: this.angesteckt ? 7 : 3, AuthON: 0, Authreq: 0, 'Enable sys': this.frei ? 1 : 0, 'Enable user': this.frei ? 1 : 0, 'Max curr': this.frei ? this.strom : 0, 'Max curr %': 1000, 'Curr HW': 16000, 'Curr user': this.strom, 'Curr FS': 0, 'Tmo FS': 0, 'Curr timer': 0, 'Tmo CT': 0, Setenergy: 0, Output: 0, Input: 0, Serial: '12345678', Sec: 2 });
        } else if (wort === 'report' && a === '3') {
            this.sende({ ID: '3', U1: 230, U2: 230, U3: 230, I1: i, I2: i, I3: i, P: i * 230 * 3, PF: i ? 1000 : 0, 'E pres': 0, 'E total': 123456, Serial: '12345678', Sec: 3 });
        } else if (wort === 'report') {
            this.sende({ ID: a, 'Session ID': 1, 'Curr HW': 16000, 'E start': 0, 'E pres': 0, 'started[s]': 0, 'ended[s]': 0, started: '0', ended: '0', reason: 0, timeQ: 0, 'RFID tag': '0', 'RFID class': '0', Serial: '12345678', Sec: 4 });
        } else if (wort === 'currtime' || wort === 'curr') {
            this.strom = Number(a);
            this.frei = this.strom > 0;
            this.sende('TCH-OK :done');
        } else if (wort === 'ena') {
            this.frei = a === '1';
            this.sende('TCH-OK :done');
        } else {
            this.sende('TCH-OK :done');
        }
    }
}

module.exports = { Wallbox, adresse };
