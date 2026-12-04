import "@testing-library/jest-dom/vitest";

/**
 * jsdom implements neither of these, and both are cosmetic in the app (scrolling the view,
 * copying to the clipboard). They are stubbed here rather than guarded in the components, so
 * the components stay about the feature and not about the test environment.
 */
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = function scrollIntoView() {
    /* no layout in jsdom */
  };
}

if (!navigator.clipboard) {
  Object.defineProperty(navigator, "clipboard", {
    value: { writeText: async () => undefined },
    configurable: true,
  });
}
