export const safeUrl = (u: string | null | undefined) => (/^https?:\/\//i.test(u ?? "") ? u! : undefined)
export const num = (n: number) => new Intl.NumberFormat("en-GB").format(n)
export const count = (n: number, one: string, many = one + "s") => `${num(n)} ${n === 1 ? one : many}`
export const money = (usd: number) => new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1 }).format(usd)
const date = (iso: string, how: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", how).format(new Date(iso.slice(0, 10) + "T12:00"))
export const day = (iso: string) => date(iso, { day: "numeric", month: "short", year: "numeric" })
export const longDay = (iso: string) => date(iso, { weekday: "long", day: "numeric", month: "long", year: "numeric" })
export const month = (iso: string) => date(iso.slice(0, 7) + "-15", { month: "long", year: "numeric" })
