/**
 * Conversión de PDF a Markdown en el navegador.
 *
 * Extrae solo el texto de cada página (las imágenes pesadas de catálogos o
 * brochures se descartan) y arma un Markdown liviano. El worker de pdf.js se
 * sirve desde el propio bundle de Vite (?url), sin depender de CDNs externos.
 *
 * Si el PDF no tiene texto extraíble (por ejemplo, escaneado como imagen) o la
 * lectura falla, se devuelve { converted: false } y quien llama conserva el PDF
 * original.
 */

let pdfjsPromise = null

async function loadPdfJs() {
  if (!pdfjsPromise) {
    pdfjsPromise = Promise.all([
      import('pdfjs-dist'),
      import('pdfjs-dist/build/pdf.worker.min.mjs?url')
    ]).then(([pdfjs, worker]) => {
      pdfjs.GlobalWorkerOptions.workerSrc = worker.default
      return pdfjs
    }).catch((err) => {
      pdfjsPromise = null
      throw err
    })
  }
  return pdfjsPromise
}

export function isPdfFile(file) {
  if (!file) return false
  const name = (file.name || '').toLowerCase()
  return name.endsWith('.pdf') || file.type === 'application/pdf'
}

// Une los fragmentos de texto de una página en líneas según su posición vertical.
function pageItemsToLines(items) {
  const lines = []
  let current = []
  let currentY = null
  let lastEndX = null

  const flush = () => {
    const text = current.join('').replace(/\s+/g, ' ').trim()
    if (text) lines.push(text)
    current = []
    lastEndX = null
  }

  for (const item of items) {
    if (!item || typeof item.str !== 'string') continue
    const transform = item.transform || [1, 0, 0, 1, 0, 0]
    const x = transform[4]
    const y = transform[5]
    const height = Math.abs(transform[3]) || item.height || 10

    if (currentY !== null && Math.abs(y - currentY) > Math.max(2, height * 0.5)) {
      flush()
    }
    if (currentY === null || Math.abs(y - currentY) > Math.max(2, height * 0.5)) {
      currentY = y
    }

    if (item.str) {
      // Separar columnas/palabras cuando hay un salto horizontal visible
      if (lastEndX !== null && x - lastEndX > Math.max(1.5, height * 0.2) && current.length && !/\s$/.test(current[current.length - 1])) {
        current.push(' ')
      }
      current.push(item.str)
      lastEndX = x + (item.width || 0)
    }
    if (item.hasEOL) {
      flush()
      currentY = null
    }
  }
  flush()
  return lines
}

function escapeMarkdownLine(line) {
  // Evitar que una línea de texto se interprete como encabezado, lista o cita
  return line.replace(/^(#{1,6}\s|[-*+]\s|>\s|\d+\.\s)/, '\\$1')
}

function baseName(filename) {
  return (filename || 'documento').replace(/\.pdf$/i, '') || 'documento'
}

/**
 * @param {File} file PDF original
 * @returns {Promise<{converted: boolean, file: File, reason?: string, originalSize: number, newSize?: number, pages?: number}>}
 */
export async function convertPdfToMarkdown(file) {
  const originalSize = file.size
  let loadingTask = null
  try {
    const pdfjs = await loadPdfJs()
    const data = new Uint8Array(await file.arrayBuffer())
    loadingTask = pdfjs.getDocument({ data, isEvalSupported: false })
    const pdf = await loadingTask.promise

    const sections = []
    let textChars = 0
    for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber++) {
      const page = await pdf.getPage(pageNumber)
      const content = await page.getTextContent()
      const lines = pageItemsToLines(content.items || [])
      page.cleanup()
      if (lines.length === 0) continue
      const body = lines.map(escapeMarkdownLine).join('\n')
      textChars += lines.join('').replace(/\s/g, '').length
      sections.push(pdf.numPages > 1 ? `## Página ${pageNumber}\n\n${body}` : body)
    }

    const pages = pdf.numPages
    // Menos de ~20 caracteres útiles por página en promedio: probablemente escaneado
    if (textChars < Math.max(20, pages * 20)) {
      return { converted: false, file, reason: 'no_text', originalSize, pages }
    }

    const title = baseName(file.name)
    const markdown = `# ${title}\n\n${sections.join('\n\n')}\n`
    const mdFile = new File([markdown], `${title}.md`, {
      type: 'text/markdown',
      lastModified: Date.now()
    })

    // Si el Markdown no es más liviano (PDF ya mínimo), no vale la pena reemplazar
    if (mdFile.size >= originalSize) {
      return { converted: false, file, reason: 'not_smaller', originalSize, pages }
    }

    return { converted: true, file: mdFile, originalSize, newSize: mdFile.size, pages }
  } catch (err) {
    console.warn('No se pudo convertir el PDF a Markdown:', err)
    return { converted: false, file, reason: 'error', originalSize }
  } finally {
    if (loadingTask) {
      try { await loadingTask.destroy() } catch { /* ignorar */ }
    }
  }
}

export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return ''
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
