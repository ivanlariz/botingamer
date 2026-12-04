# Botín Gamer

Motor de chollos gaming: lee feeds de tiendas afiliadas, detecta bajadas de precio,
genera la web [botingamer.es](https://botingamer.es) y publica en
[@BotinGamer](https://t.me/BotinGamer).

## Cómo funciona

Cada 15 minutos, GitHub Actions (`.github/workflows/motor.yml`):

1. `python -m motor.main preparar`: lee las fuentes, actualiza `datos/historial.json`,
   detecta chollos, los pone en cola y elige los que tocan (de 9 a 23 h, hora de Madrid).
   Genera la web en `sitio/`.
2. Despliega `sitio/` en Cloudflare Pages (proyecto `botingamer`).
3. `python -m motor.main publicar`: envía a Telegram los elegidos.
4. Guarda `datos/` en el repo.

Recorrido de un clic: post de Telegram → ficha `/c/<slug>/` → botón → `/ir/<clave>`
(302 al enlace de afiliado). La ficha intermedia con clic es obligatoria para Amazon.

## Secrets (Settings → Secrets and variables → Actions)

| Nombre | Qué es |
|---|---|
| `TELEGRAM_BOT_TOKEN` | token de @BotinGamerBot (BotFather) |
| `TELEGRAM_CANAL` | `@BotinGamer` |
| `TELEGRAM_CANAL_PRUEBAS` | id del canal privado «Botín Gamer PRUEBAS» (`-100…`) |
| `TRADEDOUBLER_FEED` | URL del feed de productos de TradeDoubler |
| `CLOUDFLARE_API_TOKEN` | token con permiso «Cloudflare Pages: Edit» |
| `CLOUDFLARE_ACCOUNT_ID` | id de la cuenta de Cloudflare |

Variable `MODO` (pestaña Variables): `pruebas` (por defecto, canal privado),
`produccion` (canal público) u `off`.

## Probar en local

```
pip install -r requirements.txt
python -m motor.main web
```
