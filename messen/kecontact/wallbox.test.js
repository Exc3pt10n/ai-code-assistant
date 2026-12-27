// Der Adapter läuft in einem echten js-controller und spricht über UDP mit der nachgebauten Wallbox.
const assert = require('node:assert');
const path = require('node:path');
const { tests } = require('@iobroker/testing');
const { Wallbox, adresse } = require('./wallbox');

const warte = async (was, pruefen, sekunden = 75) => {
    const ende = Date.now() + sekunden * 1000;
    for (;;) {
        const wert = await pruefen();
        if (wert) return wert;
        if (Date.now() > ende) throw new Error(`nicht eingetreten: ${was}`);
        await new Promise(r => setTimeout(r, 300));
    }
};

tests.integration(path.join(__dirname, '..'), {
    controllerVersion: 'latest',
    defineAdditionalTests({ suite }) {
        suite('nachgebaute Wallbox', getHarness => {
            let h, box;
            const lies = async id => (await h.states.getStateAsync(`kecontact.0.${id}`))?.val;
            const setze = (id, val, ack = false) => h.states.setStateAsync(id, { val, ack, from: 'system.adapter.test.0' });

            before(async function () {
                this.timeout(120000);
                h = getHarness();
                const ip = adresse();
                assert(ip, 'keine Netzadresse im Container');
                box = new Wallbox(ip);
                await box.start();
                await h.objects.setObjectAsync('0_userdata.0.ueberschuss', { type: 'state', common: { name: 'Überschuss', type: 'number', role: 'value.power', read: true, write: true }, native: {} });
                await setze('0_userdata.0.ueberschuss', 0, true);
                await h.changeAdapterConfig('kecontact', { native: { host: ip, passiveMode: false, stateSurplus: '0_userdata.0.ueberschuss', statesIncludeWallbox: false, underusage: 0, minTime: 0, regardTime: 0 } });
                await h.startAdapterAndWait(true);
            });
            after(() => box.stop());

            it('meldet Verbindung und Gerätedaten', async () => {
                await warte('Produkt', async () => (await lies('product')) === 'KC-P30-EC240422-E00');
                assert.strictEqual((await h.states.getStateAsync('kecontact.0.info.connection')).val, true);
                assert.strictEqual(await warte('Stecker', () => lies('plug')), 7);
            }).timeout(90000);

            it('lädt bei 5000 W Überschuss und pendelt sich dreiphasig bei gut 7 A ein', async () => {
                await setze('kecontact.0.automatic.photovoltaics', true);
                await setze('0_userdata.0.ueberschuss', 5000, true);
                await warte('Ladebeginn', () => box.laedt());
                console.log('      Befehle:', box.befehle.join(' | '));
                await warte('Zustand 3', async () => (await lies('state')) === 3);
                // Der Adapter rechnet anfangs mit einer Phase und erkennt die drei erst an den Messwerten
                await warte(`gut 7 A, zuletzt ${box.strom}`, () => box.strom >= 6500 && box.strom <= 7500);
            }).timeout(170000);

            it('regelt bei 8000 W hoch', async () => {
                await setze('0_userdata.0.ueberschuss', 8000, true);
                await warte('mehr Strom', () => box.strom > 10000 && box.strom <= 12000);
            }).timeout(90000);

            it('stoppt ohne Überschuss', async () => {
                await setze('0_userdata.0.ueberschuss', -500, true);
                await warte('Ladeende', () => !box.laedt());
                console.log('      Befehle:', box.befehle.join(' | '));
            }).timeout(90000);
        });
    },
});
