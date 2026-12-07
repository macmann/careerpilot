# Document templates

Classic and Compact are fixed single-column templates. ReportLab renders PDF using embedded DejaVu Sans. python-docx renders DOCX. The German defaults use A4 and English defaults use Letter. Both produce searchable text without images or decorative columns.

PDF validates the actual page count. DOCX preserves text structure and its pagination depends on the viewer. The system compares each output's text layer against the planned blocks. Unsupported PDF glyphs and right-to-left input fail validation. Template colors and margins are fixed, and PDF and DOCX are independently validated.
