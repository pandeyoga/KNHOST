// craco.config.js
const path = require("path");
require("dotenv").config();

// Check if we're in development/preview mode (not production build)
// Craco sets NODE_ENV=development for start, NODE_ENV=production for build, NODE_ENV=test for test.
// Uji tidak memakai penyunting tampilan: ia menyisipkan atribut dan membungkus teks, jadi isi yang diuji bukan isi yang dilihat pengguna.
const isDevServer = process.env.NODE_ENV === "development";

// Environment variable overrides
const config = {
  enableHealthCheck: process.env.ENABLE_HEALTH_CHECK === "true",
};

// Conditionally load health check modules only if enabled
let WebpackHealthPlugin;
let setupHealthEndpoints;
let healthPluginInstance;

if (config.enableHealthCheck) {
  WebpackHealthPlugin = require("./plugins/health-check/webpack-health-plugin");
  setupHealthEndpoints = require("./plugins/health-check/health-endpoints");
  healthPluginInstance = new WebpackHealthPlugin();
}

let webpackConfig = {
  // Tes jest (craco test) memakai alias yang sama dengan webpack (`@/` → src/), dan date-fns
  // (paket ESM) ikut ditransformasi. Fungsi (bukan objek) supaya pola bawaan CRA DIGANTI, bukan digabung.
  jest: {
    configure: (jestConfig) => ({
      ...jestConfig,
      moduleNameMapper: { ...(jestConfig.moduleNameMapper || {}), "^@/(.*)$": "<rootDir>/src/$1",
        // Peta `exports` bersyarat tidak dibaca Jest bawaan CRA — lihat jest/radixIsDevelopment.js.
        "^@radix-ui/primitive/is-development$": "<rootDir>/jest/radixIsDevelopment.js",
        // Sama: bagian paket `@radix-ui/utils/<bagian>` (dipakai cmdk → KNSelect); tanpa ini semua uji layar ber-KNSelect gagal muat.
        "^@radix-ui/utils/is-development$": "<rootDir>/jest/radixIsDevelopment.js",
        "^@radix-ui/utils/([a-z-]+)$": "<rootDir>/node_modules/@radix-ui/utils/dist/$1.js" },
      transformIgnorePatterns: ["[/\\\\]node_modules[/\\\\](?!date-fns[/\\\\]).+\\.(js|jsx|mjs|cjs|ts|tsx)$",
        "^.+\\.module\\.(css|sass|scss)$"],
    }),
  },
  eslint: {
    configure: {
      extends: ["plugin:react-hooks/recommended"],
      rules: {
        "react-hooks/rules-of-hooks": "error",
        "react-hooks/exhaustive-deps": "warn",
      },
    },
  },
  webpack: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
    },
    configure: (webpackConfig) => {

      // Add ignored patterns to reduce watched directories
        webpackConfig.watchOptions = {
          ...webpackConfig.watchOptions,
          ignored: [
            '**/node_modules/**',
            '**/.git/**',
            '**/build/**',
            '**/dist/**',
            '**/coverage/**',
            '**/public/**',
        ],
      };

      // Add health check plugin to webpack if enabled
      if (config.enableHealthCheck && healthPluginInstance) {
        webpackConfig.plugins.push(healthPluginInstance);
      }

      // Penanda akun contoh di layar masuk (nama sama dengan `KN_DEMO_DATA` di server): bawaan MATI. Ditulis sebagai nilai tetap
      // supaya cabang matinya dibuang saat build, jadi sandi contoh tidak ikut ke berkas yang dipasang.
      if (process.env.REACT_APP_KN_DEMO_DATA === undefined) {
        webpackConfig.plugins.push(new (require("webpack").DefinePlugin)({ "process.env.REACT_APP_KN_DEMO_DATA": JSON.stringify("false") }));
      } else if (process.env.REACT_APP_KN_DEMO_DATA === "true") {
        // Hasil build yang sengaja memuat akun contoh diberi tanda, supaya pemeriksanya bisa membedakannya dari sandi yang bocor.
        const { Compilation, sources } = require("webpack");
        webpackConfig.plugins.push({ apply: (compiler) => compiler.hooks.thisCompilation.tap("KnAkunContoh", (hasil) => hasil.hooks.processAssets.tap(
          { name: "KnAkunContoh", stage: Compilation.PROCESS_ASSETS_STAGE_ADDITIONAL },
          () => hasil.emitAsset("akun-contoh.txt", new sources.RawSource("Dibangun dengan REACT_APP_KN_DEMO_DATA=true: memuat akun contoh. Jangan dipasang.\n")))) });
      }

      // Suppress benign "Failed to parse source map" warnings from 3rd-party
      // packages (mis. @zxing/browser yang merujuk file .ts yang tidak ikut di-publish).
      webpackConfig.ignoreWarnings = [
        ...(webpackConfig.ignoreWarnings || []),
        /Failed to parse source map/,
      ];
      return webpackConfig;
    },
  },
};

webpackConfig.devServer = (devServerConfig) => {
  // webpack-dev-server v5 removed onBeforeSetupMiddleware/onAfterSetupMiddleware
  // (react-scripts/CRA still injects them → schema validation crash). Translate them
  // into the v5-compatible `setupMiddlewares` hook so CRA dev middleware keeps working.
  const beforeMw = devServerConfig.onBeforeSetupMiddleware;
  const afterMw = devServerConfig.onAfterSetupMiddleware;
  delete devServerConfig.onBeforeSetupMiddleware;
  delete devServerConfig.onAfterSetupMiddleware;

  // v5 removed the `https`/`http2` keys (replaced by `server`). CRA still sets `https`.
  if ("https" in devServerConfig) {
    const httpsVal = devServerConfig.https;
    delete devServerConfig.https;
    if (httpsVal) {
      devServerConfig.server =
        typeof httpsVal === "object"
          ? { type: "https", options: httpsVal }
          : { type: "https" };
    }
  }
  if ("http2" in devServerConfig) delete devServerConfig.http2;

  const originalSetupMiddlewares = devServerConfig.setupMiddlewares;
  devServerConfig.setupMiddlewares = (middlewares, devServer) => {
    if (typeof beforeMw === "function") beforeMw(devServer);
    if (typeof originalSetupMiddlewares === "function") {
      middlewares = originalSetupMiddlewares(middlewares, devServer);
    }
    // Setup health endpoints if enabled
    if (config.enableHealthCheck && setupHealthEndpoints && healthPluginInstance) {
      setupHealthEndpoints(devServer, healthPluginInstance);
    }
    if (typeof afterMw === "function") afterMw(devServer);
    return middlewares;
  };

  return devServerConfig;
};

// Wrap with visual edits (automatically adds babel plugin, dev server, and overlay in dev mode)
if (isDevServer) {
  try {
    const { withVisualEdits } = require("@emergentbase/visual-edits/craco");
    webpackConfig = withVisualEdits(webpackConfig);
  } catch (err) {
    if (err.code === 'MODULE_NOT_FOUND' && err.message.includes('@emergentbase/visual-edits/craco')) {
      console.warn(
        "[visual-edits] @emergentbase/visual-edits not installed — visual editing disabled."
      );
    } else {
      throw err;
    }
  }
}

module.exports = webpackConfig;
