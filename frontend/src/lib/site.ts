// What the server says about itself: whether it is a shared public demo.

/** GET /api/config. keep_hours is how long a public demo keeps uploads, or null. */
export type SiteConfig = {
  public_demo: boolean
  keep_hours: number | null
}

/** The warning to show visitors of a public demo, or null when there is nothing to warn about. */
export function demoNotice(config: SiteConfig | null): string | null {
  if (!config?.public_demo) return null
  const hours = config.keep_hours
  const deleted = hours ? ` and is deleted after ${hours} ${hours === 1 ? 'hour' : 'hours'}` : ''
  return `Public demo: anything you upload is visible to other visitors${deleted}. Don't upload private or sensitive documents.`
}
