/** A dataset case folder name as the backend accepts it for sample_case (service/uploads.py
 * SAMPLE_ID). Anything else in ?sample= is ignored rather than shown. */
const SAMPLE_ID = /^case_\d{3}$/

export function sampleFromParam(raw: string | string[] | undefined): string | undefined {
  const value = Array.isArray(raw) ? raw[0] : raw
  return value && SAMPLE_ID.test(value) ? value : undefined
}
