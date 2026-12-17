<?php
// Kontaktformular – zeigt bisher nur das Formular an
?>
<!DOCTYPE html>
<html lang="de">
<head><meta charset="utf-8"><title>Kontakt</title></head>
<body>
<h1>Kontakt</h1>
<form method="post" action="kontakt.php">
  <label>Name <input name="name"></label>
  <label>E-Mail <input name="email" type="email"></label>
  <label>Nachricht <textarea name="nachricht"></textarea></label>
  <button>Senden</button>
</form>
</body>
</html>
