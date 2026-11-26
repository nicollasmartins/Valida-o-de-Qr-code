/// <reference lib="webworker" />
/** Service worker do PWA: exclusivamente precache do app shell.
 *
 * Nenhuma resposta de API é cacheada: verify/export contêm PII e o fallback
 * de endpoint é manual (ARCHITECTURE §10). Chamadas falhas devem falhar
 * visivelmente, nunca servir dados antigos.
 */

import { clientsClaim } from "workbox-core";
import { createHandlerBoundToURL, precacheAndRoute } from "workbox-precaching";
import { NavigationRoute, registerRoute } from "workbox-routing";

declare let self: ServiceWorkerGlobalScope & {
  __WB_MANIFEST: Array<{ url: string; revision: string | null }>;
};

self.skipWaiting();
clientsClaim();

// Lista de arquivos do app shell injetada pelo vite-plugin-pwa no build.
precacheAndRoute(self.__WB_MANIFEST);

// SPA: navegações caem no index.html precacheados.
const appShellHandler = createHandlerBoundToURL("index.html");
const navigationRoute = new NavigationRoute(appShellHandler, {
  denylist: [/^\/api\//],
});
registerRoute(navigationRoute);

export {};
