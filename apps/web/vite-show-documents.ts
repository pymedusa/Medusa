import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import type { Plugin } from "vite";
import { isShowDocument, showDocumentSlug } from "./src/lib/show-document.ts";

/** Keep the backend's authentication and document status while serving Vite/HMR HTML. */
export function showDocuments(target: string): Plugin {
  return {
    name: "medusa-show-documents",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use(async (request, response, next) => {
        const url = new URL(request.url ?? "/", "http://localhost");
        if (
          !["GET", "HEAD"].includes(request.method ?? "") ||
          !request.headers.accept?.includes("text/html") ||
          !isShowDocument(url.pathname)
        )
          return next();
        try {
          const headers = new Headers({ Accept: "text/html" });
          for (const name of ["cookie", "authorization"] as const) {
            const value = request.headers[name];
            if (value) headers.set(name, value);
          }
          const backend = await fetch(new URL(url.pathname + url.search, target), {
            method: "HEAD",
            headers,
            redirect: "manual",
            signal: AbortSignal.timeout(10000),
          });
          if (backend.status !== 200 && backend.status !== 404) {
            response.statusCode = backend.status;
            const location = backend.headers.get("location");
            if (location) response.setHeader("Location", location);
            for (const cookie of backend.headers.getSetCookie())
              response.appendHeader("Set-Cookie", cookie);
            response.setHeader("Content-Type", "text/plain; charset=utf-8");
            return response.end(
              request.method === "HEAD"
                ? undefined
                : `Unable to load this page (${backend.status}).`,
            );
          }
          const template = await readFile(resolve(server.config.root, "index.html"), "utf8");
          const html = await server.transformIndexHtml(url.pathname + url.search, template);
          response.statusCode = showDocumentSlug(url.search) ? backend.status : 404;
          response.setHeader("Content-Type", "text/html; charset=utf-8");
          response.setHeader("Cache-Control", "no-cache");
          response.setHeader("Content-Length", Buffer.byteLength(html));
          response.end(request.method === "HEAD" ? undefined : html);
        } catch (error) {
          next(error);
        }
      });
    },
  };
}
