# 🌳 Stamtræ

Slægtsforskning i Home Assistant, med et stamtræ der ligner et rigtigt træ. Du står ved stammen, og dine aner vokser op i kronen.
Programmet søger selv efter dine aner på nettet og lægger alt, hvad det finder, til godkendelse. Du får besked på telefonen, når der er noget nyt.

## Træet

- **🌳 Aner**: dig ved stammen og forældre, bedsteforældre osv. opad i grenene. Grenene bliver tykkere, jo flere aner de bærer.
- **🌿 Efterkommere**: vælg en ane som stamme og se alle efterkommerne.
- **Klassisk**: en almindelig stamtavle med kasser, god til at printe.
- Vælg 2–9 generationer. Træk for at flytte rundt, knib eller brug musehjulet for at zoome.
- **＋-knopperne** i enderne af grenene tilføjer en far eller mor. En **gylden knop 🍃** betyder, at der ligger forslag klar.
- **⤓** gemmer træet som et billede (PNG).

## Programmet udforsker selv

Hver 6. time gennemgår programmet træet fra dig og opad. Det sker også lige efter, at du har godkendt noget.

1. For hver **afdød** person søger det efter den samme person på **WikiTree** og **Wikidata**. Navne sammenlignes med danske stavemåder (Christen/Kristen, Pedersen/Petersen, -søn/-sen, aa/å …), og så vurderes fødselsår, dødsår, sted og forældrenes navne.
2. Et fund bliver et **forslag** med en sikkerhed i procent og en begrundelse, fx »fødselsår 1860 passer«.
3. Godkender du, at det er den samme person, hentes forældre, ægtefæller og børn derfra som nye forslag. Sådan vokser træet generation for generation.
4. Intet kommer ind i træet uden godkendelse. Afviste forslag kommer ikke igen.

Levende personer søges der ikke efter. Det kan slås fra under ⚙️, men det anbefales ikke.

### Andre gratis kilder
Ved hver person er der knapper til **FamilySearch, Danish Family Search, Link-Lives, Arkivalieronline, WikiTree, Geni, MyHeritage, Københavns Stadsarkiv og Google**. Navnet er udfyldt der, hvor siden tillader det. Ellers kopieres navnet, så du kan sætte det ind i søgefeltet.

## Godkend

- Se forslagene side om side med det, der allerede står i træet. Nye oplysninger er grønne, og uenigheder er orange.
- **✅ Godkend**, **✏️ Ret først** eller **❌ Afvis**. Med »Godkend alle over 90 %« kan du godkende mange på én gang.
- Alle med en Home Assistant-bruger kan hjælpe med at godkende. Historikken viser, hvem der gjorde hvad.

## Beskeder på telefonen

Under ⚙️ → 🔔 Besked kan du vælge en eller flere telefoner med Home Assistant-appen og/eller notifikationer i Home Assistant.
Tryk på beskeden, så åbner Stamtræ direkte på ✅ Godkend.

## Personer

Navn, køn, født, døbt, død og begravet (dato og sted), erhverv, noter, kilder med links og foto.
Datoer kan skrives som `2.3.1850`, `2. marts 1850`, `1850` eller `ca. 1850`.

## GEDCOM

- **Importér**: Eksportér dit træ fra MyHeritage, Geni, Ancestry, FamilySearch eller et slægtsprogram som `.ged`, og læg det ind under ⚙️ → Import/eksport.
- **Eksportér**: Hent hele træet som `stamtrae.ged`.
- Før hver import gemmes en kopi af træet, så du kan gendanne det.

## Installation

1. Markedsplads (HACS) → ⋮ → **Brugerdefinerede repositories** → tilføj `https://github.com/amigoogfutte/Stamtrae` som type **Integration**.
2. Installer **Stamtræ** og genstart Home Assistant.
3. Indstillinger → Enheder og tjenester → **Tilføj integration** → *Stamtræ*.
4. Åbn **Stamtræ** i sidemenuen, eller gå til `https://<din-home-assistant>/stamtrae-start`.
   På iPhone: åbn adressen i Safari → Del → **Føj til hjemmeskærm**.

## Data

- Træet ligger i `/config/stamtrae/stamtrae.json`, og fotos ligger i `/config/stamtrae/fotos/`. Begge kommer med i Home Assistants backup.
- Til WikiTree og Wikidata sendes kun navn, år og sted på **afdøde** personer, når der søges, og højst ét opslag i sekundet.
