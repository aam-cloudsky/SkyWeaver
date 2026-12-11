// Where the backend is. In development the two addresses come from
// frontend/.env. Served by the backend itself (a container, or
// SKYWEAVER_STATIC_DIR) the page and the backend share one address, so the
// address of the page is the fallback.

const env = import.meta.env

export const API_BASE: string =
  env.VITE_API_BASE_URL || window.location.origin

export const WS_BASE: string =
  env.VITE_WS_BASE_URL || window.location.origin.replace(/^http/, 'ws')
