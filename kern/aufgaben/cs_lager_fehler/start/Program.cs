using Lager;

var lager = new Lagerbestand();
lager.Zugang("Schrauben", 10);
lager.Abbuchen("Schrauben", 4);
Console.WriteLine($"Schrauben: {lager.Bestand("Schrauben")}");
