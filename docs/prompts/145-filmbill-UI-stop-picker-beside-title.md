# UI: the stop picker beside the project's name

Asked (2027-01-02, with a screenshot): "within a project, the stop selector is to far to the side and can easily be overlooked, it should be right next to the project titel in the same size as the main titel. the little text right next to the dropdown can be removed, the project number moved to the right and the status can be on the right of the dropdown."

**Built (D388, web only):**
- The project header reads: name, stop picker, status, and the project number at the far right. Without stops the status follows the name.
- The picker has the name's size and weight. The visible word "Show" / "Anzeige" is gone; it stays as the picker's accessible name.
- From 1024 px the header is one row: a long project name wraps inside itself, a long stop name is cut off. Narrower, the row wraps.
- A long stop name used to push the page sideways on a phone; it no longer does.
