// The checked project's own Vite config (vite.config.ts in the folder the server is started from),
// with three changes made by the gate:
//
// 1. The dependency cache lives in the gate's own folder instead of node_modules/.vite.
//    Why: node_modules is a symlink to the main copy in worktrees, and Vite keys that cache by the
//    project folder. A server started from a worktree with the default cache rewrites the main
//    copy's node_modules/.vite, which other running demos are reading from.
// 2. The server answers /__gate_id with the id of the gate run that started it, so a gate never
//    mistakes another session's server on the same port for its own.
// 3. The terminal is not cleared.
//
// Vite itself is loaded from the checked project's node_modules, not from wherever this file sits,
// so the gate folder works from any place on disk.
import path from "node:path"
import { createRequire } from "node:module"
import { pathToFileURL } from "node:url"

export default async (env) => {
  const root = process.cwd()
  const fromProject = createRequire(path.join(root, "package.json"))
  const viteDir = path.dirname(fromProject.resolve("vite/package.json"))
  const { loadConfigFromFile, mergeConfig } = await import(pathToFileURL(path.join(viteDir, "dist/node/index.js")).href)
  const loaded = await loadConfigFromFile(env, path.join(root, "vite.config.ts"), root)
  const cacheDir = process.env.GATE_VITE_CACHE || path.join(root, "gate/.cache/vite")
  return mergeConfig(loaded ? loaded.config : {}, {
    cacheDir,
    clearScreen: false,
    server: { fs: { allow: [cacheDir] } },
    plugins: [
      {
        name: "gate-id",
        configureServer(server) {
          server.middlewares.use("/__gate_id", (_req, res) => {
            res.setHeader("Content-Type", "text/plain")
            res.end(process.env.GATE_RUN_ID || "")
          })
        },
      },
    ],
  })
}
