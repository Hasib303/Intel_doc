# DocIntel user guide

## Upload and review an invoice

1. **Choose your files.** Open the file picker in the left sidebar and select one or more files. DocIntel accepts PDFs, JPG, PNG, and TIFF images, Excel files, and CSV files. Upload starts as soon as you confirm your selection.
2. **Watch the status.** The files appear in the sidebar and the first file opens automatically. Click any filename to see its details. The status beside each filename updates as DocIntel reads the file.
3. **Review the results.** The detail panel shows the invoice number, date, supplier, customer, subtotal, tax, total, and currency. Check blank fields and fields marked with a warning symbol against your invoice. If DocIntel found line items, they appear in a table. Open **Extracted text** to see the text DocIntel read.
4. **Correct any errors.** Look above the invoice fields for issues such as a missing value or a total that does not match the subtotal plus tax. Edit the fields or existing line items, then click **Save corrections**. DocIntel saves your changes and checks the invoice again. For example, if the subtotal is 100.00 and the tax is 10.00, check the original invoice before changing a total of 115.00 to 110.00.

| Status in the sidebar | What it means |
| --- | --- |
| `queued` | Your file is waiting to be read. |
| `processing` | DocIntel is reading the file and checking the results. |
| `needs_review` | Open the file and review the issues listed above the invoice fields. |
| `completed` | DocIntel finished reading the file and flagged no issues. |
| `failed` | DocIntel could not process the file. Open it to read the error. Click **Reprocess** to retry, or upload a readable copy if the file is damaged. |

## Why an invoice needs review

An invoice shows `needs_review` when DocIntel flags at least one error or warning.

| Issue | What triggers it |
| --- | --- |
| Missing field | The invoice number, invoice date, supplier, customer, subtotal, tax, total, or currency is blank. |
| Negative amount | The subtotal, tax, or total is below zero. |
| Invalid number | The subtotal, tax, or total can’t be read as a number. |
| Invalid currency | The currency value is present and has a length other than three characters. |
| Total mismatch | The subtotal plus tax differs from the invoice total. |
| Line item mismatch | A line item’s quantity times its unit price differs from its stated amount. |
| Subtotal mismatch | The line item amounts add up to a different subtotal. |
| Duplicate invoice | Another saved document has the same invoice number and supplier. |
| Uncertain result | DocIntel flags an extracted value as uncertain. The built-in extractor also flags line items for review. |

## Find a document again

The sidebar shows recent uploads. To find an older document, enter a filename, invoice number, supplier, customer, or words from the document in the search box. Click **Search**, then click a result to reopen the saved invoice and see any corrections. To return to recent uploads, clear the search box and click **Search** again.

Open **History** inside a document to see when it was processed, which fields were corrected, and whether processing was retried.
