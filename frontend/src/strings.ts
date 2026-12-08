// Every user-facing string in the app. `hi` must have exactly the keys of `en`
// (the `Strings` type enforces it), so a missing translation is a type error.

export const en = {
  appTitle: 'GST Reconciliation',
  login: 'Log in',
  email: 'Email',
  password: 'Password',
  loginFailed: 'Incorrect email or password',
  sessionExpired: 'Your session has expired. Please log in again.',
  logout: 'Log out',
  loading: 'Loading…',
  loadFailed: 'Could not load. Please try again.',
  clients: 'Clients',
  search: 'Search by name or GSTIN',
  addClient: 'Add client',
  name: 'Name',
  gstin: 'GSTIN',
  phone: 'Phone (optional)',
  state: 'State',
  stateFromGstin: 'Filled in from the GSTIN',
  save: 'Save',
  cancel: 'Cancel',
  noClients: 'No clients yet. Add your first client to get started.',
  noMatches: 'No clients match your search.',
  period: 'Month',
  month: 'Month',
  year: 'Year',
  open: 'Open',
  invalidPeriod: 'That month is not valid.',
  clientNotFound: 'Client not found.',
  backToClients: 'Back to clients',
  periodComingSoon: 'Uploads and reconciliation for this month come next.',
} as const

export type Strings = { [K in keyof typeof en]: string }

export const hi: Strings = {
  appTitle: 'GST मिलान',
  login: 'लॉग इन करें',
  email: 'ईमेल',
  password: 'पासवर्ड',
  loginFailed: 'ईमेल या पासवर्ड गलत है',
  sessionExpired: 'आपका सत्र समाप्त हो गया है। कृपया फिर से लॉग इन करें।',
  logout: 'लॉग आउट',
  loading: 'लोड हो रहा है…',
  loadFailed: 'लोड नहीं हो सका। कृपया फिर से कोशिश करें।',
  clients: 'क्लाइंट',
  search: 'नाम या GSTIN से खोजें',
  addClient: 'क्लाइंट जोड़ें',
  name: 'नाम',
  gstin: 'GSTIN',
  phone: 'फ़ोन (वैकल्पिक)',
  state: 'राज्य',
  stateFromGstin: 'GSTIN से भरा गया',
  save: 'सहेजें',
  cancel: 'रद्द करें',
  noClients: 'अभी कोई क्लाइंट नहीं है। शुरू करने के लिए पहला क्लाइंट जोड़ें।',
  noMatches: 'आपकी खोज से कोई क्लाइंट नहीं मिला।',
  period: 'महीना',
  month: 'महीना',
  year: 'वर्ष',
  open: 'खोलें',
  invalidPeriod: 'यह महीना मान्य नहीं है।',
  clientNotFound: 'क्लाइंट नहीं मिला।',
  backToClients: 'क्लाइंट सूची पर वापस',
  periodComingSoon: 'इस महीने के अपलोड और मिलान अगले चरण में आएँगे।',
}

export type Lang = 'en' | 'hi'

export const STRINGS: Record<Lang, Strings> = { en, hi }
