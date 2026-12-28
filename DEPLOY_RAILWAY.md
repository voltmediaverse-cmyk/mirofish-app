# Deploy de MiroFish en Railway (un solo servicio)

La imagen (`Dockerfile` multi-stage) compila el frontend Vue y lo sirve desde Flask con
`gunicorn` (1 worker, 8 threads) en el mismo dominio que la API. `railway.toml` ya
configura el build con Dockerfile, el healthcheck `/health` y el reinicio `ON_FAILURE`.

## 1. Crear el servicio
1. Railway > **New Project** > **Deploy from GitHub repo** y elegí este repo (rama a desplegar).
2. Railway detecta `railway.toml` y construye con el `Dockerfile`. No hace falta comando de inicio.

## 2. Volumen persistente (obligatorio)
Service > **Settings > Volumes > Add volume**, mount path:

```
/app/backend/uploads
```

Ahí viven proyectos, simulaciones, reportes y la base de usuarios `auth.db`. Sin volumen,
todo se borra en cada deploy. (Railway no admite la instrucción `VOLUME` en el Dockerfile,
por eso se configura desde el panel.)

## 3. Variables de entorno
Service > **Variables** (ver `.env.production.example`):

| Variable | Valor |
|---|---|
| `FLASK_ENV` | `production` |
| `LLM_API_KEY` | API key de OpenAI |
| `LLM_BASE_URL` | `https://api.openai.com/v1` |
| `LLM_MODEL_NAME` | `gpt-6-luna` |
| `ZEP_API_KEY` | API key de Zep Cloud |
| `AUTH_SECRET_KEY` | clave aleatoria larga (≥ 48 caracteres) |
| `ADMIN_EMAIL` | `voltmediaverse@gmail.com` |
| `ADMIN_PASSWORD` | contraseña fuerte del admin |
| `AUTH_DB_PATH` | `/app/backend/uploads/auth.db` (opcional, es el default) |
| `PADDLE_WEBHOOK_SECRET` | secreto del destino de notificaciones de Paddle |
| `PADDLE_STARTER_PRICE_ID` | `pri_01mayjczac7d0bneqbxbvv04h4` |
| `PADDLE_PRO_PRICE_ID` | `pri_01mayjdp917tz8f5s8zgmdgy5c` |
| `PADDLE_API_KEY` | (recomendado) API key de Paddle con lectura de clientes |
| `CORS_ORIGINS` | `https://mirofish-landing.vercel.app` (solo si otro dominio llama a la API) |

`PORT` lo inyecta Railway automáticamente. **No** definas `AUTH_DISABLED` (o dejalo en `false`).

## 4. Dominio
Service > **Settings > Networking > Generate Domain** (o conectá tu dominio). Abrí la URL:
tiene que aparecer la pantalla de acceso. Entrá con `ADMIN_EMAIL` / `ADMIN_PASSWORD`.

## 5. Webhook de Paddle
Paddle > **Developer tools > Notifications > New destination**:

- URL: `https://<tu-dominio-railway>/api/billing/paddle-webhook`
- Eventos: `subscription.created`, `subscription.activated`, `subscription.updated`,
  `subscription.canceled`, `subscription.past_due`, `subscription.paused`,
  `subscription.resumed`, `transaction.completed`, `customer.created`, `customer.updated`.
- Copiá el **secret key** del destino a `PADDLE_WEBHOOK_SECRET`.

Los webhooks de suscripción de Paddle traen el `customer_id` pero no siempre el email.
La app toma el email de `customer.created`/`customer.updated`, de `custom_data.email`
si el checkout lo envía, o consulta la API de Paddle si configurás `PADDLE_API_KEY`.

## 6. Flujo del cliente
1. Paga en la landing (checkout de Paddle).
2. Paddle llama al webhook y la app crea el usuario con su plan (Starter/Pro) activo.
3. El cliente abre la app > pestaña **Activar suscripción** > ingresa el email de compra y elige contraseña.
4. Si cancela o queda impago, el acceso se bloquea automáticamente. El admin nunca se bloquea.

El admin puede dar acceso gratis (socio, testers) desde **Usuarios** (abajo a la izquierda) o con
`POST /api/auth/admin/users`.

## 7. Verificación rápida
```bash
curl -i https://<dominio>/health                     # 200
curl -i https://<dominio>/api/graph/project/list     # 401 sin sesión
```

## Licencia (AGPL-3.0)
MiroFish es AGPL-3.0. Si ofrecés esta versión modificada como servicio a terceros, tenés que
poner a disposición de esos usuarios el código fuente completo de la versión modificada
(por ejemplo, un enlace a un repo público con estos cambios) y mantener la licencia y los avisos
de copyright.
