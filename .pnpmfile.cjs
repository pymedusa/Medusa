module.exports = {
  hooks: {
    readPackage(pkg) {
      // Hey API 0.99 requires the JS compiler API, which TypeScript 7 removed.
      // Give only the generator TS 6; keep the application's TS 7 compiler.
      if (pkg.name === "@hey-api/openapi-ts" && pkg.version === "0.99.0") {
        delete pkg.peerDependencies.typescript;
        pkg.dependencies.typescript = "6.0.3";
      }
      return pkg;
    },
  },
};
