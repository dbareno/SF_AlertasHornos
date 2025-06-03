//inicializar en consola usando npm init -y
//luego en consola npm install express whatsapp-web.js qrcode-terminal
//luego usar node (ruta_relativa)/index.js para inicializar el servicio
//Escanear codigo de whatsapp.

const express = require('express');
const { Client, LocalAuth } = require('whatsapp-web.js');
const qrcode = require('qrcode-terminal');

const app = express();
const port = 3000;

app.use(express.json());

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
    console.log('✅ Cliente de WhatsApp listo');
});

client.initialize();

// 🔄 Endpoint para enviar a grupo o número individual
app.post('/api/mensaje', async (req, res) => {
    const { grupo, numero, mensaje } = req.body;

    try {
        if (grupo) {
            const chats = await client.getChats();
            const targetGroup = chats.find(chat => chat.isGroup && chat.name === grupo);

            if (!targetGroup) {
                return res.status(404).send(`❌ Grupo '${grupo}' no encontrado`);
            }

            await client.sendMessage(targetGroup.id._serialized, mensaje);
            return res.send('✅ Mensaje enviado al grupo');
        }

        if (numero) {
            const numeroFormateado = numero.includes('@c.us') ? numero : `${numero}@c.us`;
            await client.sendMessage(numeroFormateado, mensaje);
            return res.send('✅ Mensaje enviado al número');
        }

        return res.status(400).send("❌ Debes especificar 'grupo' o 'numero' en el cuerpo del POST");

    } catch (error) {
        console.error('❌ Error al enviar mensaje:', error);
        return res.status(500).send('❌ Error interno del servidor');
    }
});

app.listen(port, () => {
    console.log(`🚀 Servidor escuchando en http://localhost:${port}`);
});
