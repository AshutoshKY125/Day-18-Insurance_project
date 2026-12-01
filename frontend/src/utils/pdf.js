/**
 * Quick checks on a chosen file before uploading it. They mirror policy-analyzer-service's
 * own checks (magic bytes + 10 MB limit) so a wrong file fails instantly, not after a
 * 10 MB upload. The server repeats every check: a browser can be bypassed.
 */

export const MAX_PDF_BYTES = 10 * 1024 * 1024;
const PDF_MAGIC = [0x25, 0x50, 0x44, 0x46]; // "%PDF": the first 4 bytes of every PDF

/** @returns {Promise<string|null>} an error message, or null when the file looks fine */
export async function checkPdf(file) {
  if (!file) return 'Please choose a PDF file.';
  if (file.size === 0) return 'That file is empty.';
  if (file.size > MAX_PDF_BYTES) return 'That file is larger than 10 MB.';
  // The file NAME and type can lie; the first bytes can't.
  try {
    const head = await readFirstBytes(file, PDF_MAGIC.length);
    if (!PDF_MAGIC.every((byte, i) => head[i] === byte)) {
      return 'That file is not a PDF. Please upload the policy wording PDF.';
    }
  } catch {
    // The file could not be read locally: let the server decide.
  }
  return null;
}

/**
 * FileReader instead of the newer Blob.arrayBuffer(): it works in every browser (and in
 * the jsdom test environment), which the newer API does not.
 */
function readFirstBytes(file, count) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new Uint8Array(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(file.slice(0, count));
  });
}
