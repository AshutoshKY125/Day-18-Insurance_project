/**
 * Hand a downloaded file to the browser's "save" behaviour.
 *
 * Downloads go through `request()` (so they carry the access token and get the same error
 * handling as every other call), which leaves us with a Blob in memory. A temporary
 * object URL plus a clicked <a download> turns it into a normal browser download.
 *
 * @param {{ blob: Blob, fileName: string }} file
 */
export function saveFile({ blob, fileName }) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = fileName;
  link.rel = 'noopener';
  document.body.append(link);
  link.click();
  link.remove();
  // Revoke later, not immediately: some browsers start reading the URL after click() returns.
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}
