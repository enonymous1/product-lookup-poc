import { defineConfig } from "vite";
export default defineConfig({
    // Relative asset paths: the built site works at a domain root AND at a
    // GitHub Pages project subpath (https://<user>.github.io/<repo>/)
    // without hardcoding the repo name.
    base: "./",
});
