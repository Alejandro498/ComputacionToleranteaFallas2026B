const express = require("express");
const os = require("os");

const app = express();
const port = Number(process.env.PORT || 3000);
const message = process.env.APP_MESSAGE || "Hola";

app.get("/", (_req, res) => {
  res.type("text/plain").send(`${message} desde ${os.hostname()}\n`);
});

app.get("/health", (_req, res) => {
  res.json({ status: "ok", pod: os.hostname() });
});

app.get("/ready", (_req, res) => {
  res.json({ status: "ready", pod: os.hostname() });
});

app.listen(port, () => {
  console.log(`escuchando en el puerto ${port}`);
});
