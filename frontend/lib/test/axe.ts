import axe from "axe-core"

/**
 * Runs axe on a rendered container (Vitest + jsdom) and returns the serious and critical
 * violations as short strings, so a failing test names the rule and the element.
 * jsdom has no layout or colors: color-contrast runs in the browser (e2e/case-review.spec.ts).
 */
export async function seriousAxeViolations(container: Element): Promise<string[]> {
  const result = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  })
  return result.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(" ")}`))
}
