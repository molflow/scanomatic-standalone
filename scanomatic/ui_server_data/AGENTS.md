# Browser pages and bundles

Flask serves these files from the Python package. Start with the URL in `ui_pages.py` to find its HTML file or Jinja template. For example, `/compile` uses `compile.html` and `/settings` renders `templates/settings.html`. [Page routes](../ui_server/ui_pages.py) · [Compile page](compile.html) · [Settings template](templates/settings.html)

- **Project workflow pages.** HTML event handlers call exported functions such as `som.Compile`. Follow that name through `js/som/index.js` to the implementation and its HTTP request. Keep the export and the handler in sync when renaming one. [Public exports](js/som/index.js) · [Compilation requests](js/som/compile.js)
- **Cell-count calibration (CCC).** The React entry point mounts `RootContainer` into `CCC.html`. UI components and containers live under `js/ccc/`. The request URLs, payloads and error handling are in `js/ccc/api.js`. [React entry point](js/ccc/index.jsx) · [API client](js/ccc/api.js) · [Flask calibration routes](../ui_server/calibration_api.py)

Webpack builds `som.js` and `ccc.js` into `js/somlib/`. Edit the source and use `npm run dev` at the repository root to watch and rebuild, then refresh the page. A production build uses `npm run build`. The Docker build copies the generated assets into the Python wheel. [Webpack entries and output](../../webpack.config.js) · [Docker build](../../Dockerfile)

Browser unit tests live in `js/tests/`. Run `npm test` for Jasmine/Karma in headless Chrome. The root `npm run lint` covers the CCC and JavaScript test trees. For page navigation or a form that submits a job, use the Compose browser tests as well. [Client tests](js/tests/) · [Karma configuration](../../karma.conf.js) · [Analysis form test](../../tests/system/test_analysis.py)
