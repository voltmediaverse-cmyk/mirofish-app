import { createI18n } from 'vue-i18n'
import languages from '../../../locales/languages.json'

const localeFiles = import.meta.glob('../../../locales/!(languages).json', { eager: true })

const messages = {}
const availableLocales = []

for (const path in localeFiles) {
  const key = path.match(/\/([^/]+)\.json$/)[1]
  if (languages[key]) {
    messages[key] = localeFiles[path].default
    availableLocales.push({ key, label: languages[key].label })
  }
}

// Español primero en el selector
const ORDER = ['es', 'en', 'zh']
availableLocales.sort((a, b) => {
  const ia = ORDER.indexOf(a.key), ib = ORDER.indexOf(b.key)
  return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib)
})

// Español por defecto. Si el idioma guardado no fue elegido a mano (default viejo 'zh'), pasa a 'es'.
const storedLocale = localStorage.getItem('locale')
const chosenByUser = localStorage.getItem('localeChosen') === '1'
const savedLocale = storedLocale && messages[storedLocale] && (chosenByUser || storedLocale !== 'zh')
  ? storedLocale
  : 'es'
localStorage.setItem('locale', savedLocale)

const i18n = createI18n({
  legacy: false,
  locale: savedLocale,
  fallbackLocale: ['en', 'zh'],
  messages
})

export { availableLocales }
export default i18n
