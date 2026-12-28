// Starts the viewer. A file of its own, so that the page needs no inline script.
window.ui = SwaggerUIBundle({
  url: "/api/v1/openapi.json",
  dom_id: "#swagger-ui",
  deepLinking: true,
  docExpansion: "list",
  defaultModelsExpandDepth: -1,
  tryItOutEnabled: false,
  validatorUrl: null,
  // The API refuses changes from a signed-in browser without this header.
  requestInterceptor: (request) => {
    request.headers["X-DataSentinel-Client"] = "docs";
    return request;
  },
});
