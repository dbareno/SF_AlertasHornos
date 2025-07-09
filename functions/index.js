const express = require('express');
const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');
const fs = require('fs');
const path = require('path');

const app = express();
const port = 3000;
app.use(express.json());

let clientReady = false;

const client = new Client({
    authStrategy: new LocalAuth(),
    puppeteer: {
        headless: true,
        args: ['--no-sandbox', '--disable-setuid-sandbox']
    }
});

client.on('qr', (qr) => {
    console.log('📱 Escanea este QR para vincular WhatsApp:');
    qrcode.generate(qr, { small: true });
});

client.on('ready', () => {
    console.log(`[${new Date().toLocaleString()}] Cliente de WhatsApp listo ✅`);
    clientReady = true;
});

client.initialize();

app.post('/api/mensaje', async (req, res) => {
    if (!clientReady) {
        return res.status(503).send('Cliente de WhatsApp aún no está listo, intenta nuevamente en unos segundos.');
    }

    const { grupo, numero, mensaje } = req.body;

    try {
        if (grupo) {
            const chats = await client.getChats();
            const targetGroup = chats.find(chat => chat.isGroup && chat.name === grupo);

            if (!targetGroup) {
                return res.status(404).send(`Grupo '${grupo}' no encontrado`);
            }

            await client.sendMessage(targetGroup.id._serialized, mensaje);
            return res.send('Mensaje enviado al grupo');
        }

        if (numero) {
            const numeroLimpio = numero.replace(/\D/g, '');
            const numeroFormateado = `${numeroLimpio}@c.us`;
            await client.sendMessage(numeroFormateado, mensaje);
            return res.send('Mensaje enviado al número');
        }

        return res.status(400).send("Debes especificar 'grupo' o 'numero' en el cuerpo del POST");

    } catch (error) {
        console.error('Error al enviar mensaje:', error);
        return res.status(500).send('Error interno del servidor');
    }
});

app.post('/api/reset-session', async (req, res) => {
    try {
        const authPath = path.join(__dirname, '.wwebjs_auth');
        fs.rmSync(authPath, { recursive: true, force: true });
        res.send('Sesión de WhatsApp eliminada. Reinicia el servidor para escanear nuevamente.');
    } catch (error) {
        console.error('Error al eliminar sesión:', error);
        res.status(500).send('Error al eliminar sesión.');
    }
});

app.listen(port, () => {
    console.log(`[${new Date().toLocaleString()}] Servidor escuchando en http://localhost:${port}`);
});
