import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import type { Plugin } from "vite"
import { defineConfig } from "vitest/config"

/** The fonts the first screen is drawn in: the title, the text and the counts. */
const FIRST_FONTS = ["vt323-latin-400", "ibm-plex-sans-latin-wght", "ibm-plex-mono-latin-400"]

/**
 * Text is drawn once, in its own font. The browser would otherwise find the fonts only after
 * the first draw, show a stand-in of another width, and swap. So the page asks for them
 * first, and no text is drawn in a stand-in while they arrive.
 */
function steadyFonts(): Plugin {
  return {
    name: "steady-fonts",
    enforce: "post",
    generateBundle(_, bundle) {
      for (const file of Object.values(bundle))
        if (file.type === "asset" && file.fileName.endsWith(".css"))
          file.source = String(file.source).replace(/font-display:\s*swap/g, "font-display:block")
    },
    transformIndexHtml(_, { bundle }) {
      if (!bundle) return
      return FIRST_FONTS.map((font) => {
        const file = Object.keys(bundle).find((name) => name.includes(`/${font}-`) && name.endsWith(".woff2"))
        if (!file) throw new Error(`${font} is not in the build, so the page would load in a stand-in font. Import it in src/index.css or change FIRST_FONTS.`)
        return { tag: "link", attrs: { rel: "preload", as: "font", type: "font/woff2", href: `./${file}`, crossorigin: true }, injectTo: "head-prepend" as const }
      })
    },
  }
}

// Relative asset paths, so the built folder works wherever it is served from.
// `npm run dev` passes /api through to the watch page's own server.
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss(), steadyFonts()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  // Libraries apart from Scout's own code, so a change to Scout leaves them in the browser's
  // cache. All of it still loads at once: splitting by tab would make switching tabs flash.
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          groups: [
            { name: "react", test: /node_modules\/(react|react-dom|scheduler)\//, priority: 2 },
            { name: "libraries", test: /node_modules\//, priority: 1 },
          ],
        },
      },
    },
  },
  server: { proxy: { "/api": process.env.SCOUT_API ?? "http://127.0.0.1:8765" } },
})
