import React from 'react'

// Plain facts about what the app does with data. Keep it in step with the code and with where it is hosted.
export default function Privacy({ backLabel }) {
  return (
    <article className="privacy">
      <p><a href="#/">{backLabel}</a></p>
      <h1>Privacy</h1>
      <p className="setup-hint">This is a plain-language draft. A lawyer has not reviewed it.</p>

      <h2>Before you upload</h2>
      <p>
        This site reads documents with Google's Gemini service, currently on its free tier. Google may use what is sent
        on that tier to improve its products, people at Google may read it, and Google asks users not to send personal
        or confidential information. Do not upload documents you need to keep private.
      </p>

      <h2>What is stored</h2>
      <ul>
        <li>Your email address. Your password is stored only as a scrambled form that cannot be read back.</li>
        <li>Your business name and BIN, if you enter them.</li>
        <li>The files you upload, the text read from them, the invoice values, your corrections and a record of each processing step.</li>
      </ul>

      <h2>Where it goes</h2>
      <ul>
        <li>Database: Neon, in Singapore. Files: Neon or Render, in Singapore.</li>
        <li>The server that does the reading: Render, in Singapore. The website itself: Vercel.</li>
        <li>Google Gemini receives the text read from your documents and the words you type into search by meaning. It does not receive the files themselves.</li>
      </ul>
      <p>These companies keep their own technical logs, which can include your IP address.</p>

      <h2>In your browser</h2>
      <p>There are no advertising or tracking cookies. Your sign-in is kept in the browser tab and is gone when you close it.</p>

      <h2>Deleting</h2>
      <ul>
        <li>One document: open it and choose Delete. Its file, text, values and corrections go with it.</li>
        <li>Everything: open My business and choose Delete account.</li>
        <li>Deleted records can still be recovered from the database's history for about 6 hours.</li>
        <li>What was already sent to Google is not removed by deleting it here.</li>
      </ul>
      <p>Until you delete them, documents are kept. On a free hosting plan they can also be lost, so keep your own copies.</p>
    </article>
  )
}
