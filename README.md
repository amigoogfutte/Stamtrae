# 🌳 Stamtræ

Slægtsforskning i Home Assistant, med et stamtræ der ligner et rigtigt træ. Du står ved stammen, og dine aner vokser op i kronen.
Programmet søger selv efter dine aner på nettet og lægger alt, hvad det finder, til godkendelse. Du får besked på telefonen, når der er noget nyt.

## Træet

- **🌍 Hele slægten**: alle i træet på én gang, fra de ældste øverst til de yngste nederst, med søskende, ægtefæller, onkler, tanter, fætre og kusiner. Generationerne står i venstre side med årstal, og hver gren af slægten har sin egen farve. Tryk på en generation, en farve eller et sted i træet for at komme tættere på. **⭐** finder dig selv igen, og **⤢** viser det hele. Dem, der endnu ikke er koblet på nogen, står i en boks for sig.
- **🌳 Aner**: dig ved stammen og forældre, bedsteforældre osv. opad i grenene. Grenene bliver tykkere, jo flere aner de bærer.
- **🌿 Efterkommere**: vælg en ane som stamme og se alle efterkommerne.
- **Klassisk**: en almindelig stamtavle med kasser, god til at printe.
- **Vifte** (under 🌳 Aner): dine aner i en halvcirkel med en farve til hver bedsteforælder. Tomme felter med **+** viser, hvor der mangler nogen.
- Vælg 2–9 generationer. Træk for at flytte rundt, knib eller brug musehjulet for at zoome.
- **＋-knopperne** i enderne af grenene tilføjer en far eller mor. En **gylden knop 🍃** betyder, at der ligger forslag klar.
- **⤓** gemmer træet som et billede (PNG).

## ✨ Overblik

- **✨ Overblik**: hvor mange aner du har fundet i hver generation, de næste mærkedage og det næste, du kan lede efter, med link til de rigtige kirkebøger. **🤝 Hvem er I for hinanden?** viser slægtskabet mellem to personer og vejen imellem dem.
- **🎂 Mærkedage**: fødselsdage og bryllupsdage det næste år for de levende, dine aner eller alle i træet.
- **🗺️ Kort**: hvor slægten blev født, døbt, gift og begravet. Skyderen viser slægten år for år, og stregerne viser, hvordan dine aner flyttede. Er der flere byer med samme navn, vælges den, der ligger nærmest familiens andre steder. Tryk på et sted for at vælge en anden.
- **🩺 Tjek træet**: finder årstal og aldre, der ikke kan passe, mulige dubletter og personer, der ikke er markeret som afdøde. Er noget rigtigt, som det står, kan det skjules.
- **📊 Tal**: navne, steder, erhverv, levealder, børneflokke m.m.
- **📖 Slægtsbog**: en bog om en persons aner med viftetavle, livshistorier, fotos og kilder. Den kan udskrives eller gemmes som PDF.

På hver person står slægtskabet til dig, et **livsforløb** år for år (med eller uden Danmarkshistorien) og en **📖 livshistorie**, der kan læses op. Teksterne er skrevet ud fra det, der står i træet, og der digtes ikke noget til.

## Søg overalt

Under **🔎 Udforsk** (eller i søgefeltet øverst) skriver du det, du ved, fx `Jens Hansen f. 1850 i Vildbjerg`. Så spørges alle kilder på én gang:

| Kilde | Hvad den giver |
|---|---|
| **WikiTree** | Personer med forældre, ægtefæller og børn, og hele grene af aner |
| **Wikidata** | Kendte personer, adel, præster og kongehuse, og links til samme person på WikiTree, Geni og FamilySearch |
| **Gamle aviser** | Omtaler i danske aviser, der er over 140 år gamle (Mediestream, Det Kgl. Bibliotek) |
| **Wikipedia** og **Lex** | Omtaler i artikler og Dansk Biografisk Leksikon |

Samme person fundet flere steder vises kun én gang. Er en side nede, svarer de andre stadig, og du kan se hvilken det er. Under ⚙️ → Søgning kan du slå kilder til og fra og tjekke, om de svarer.

## Folketællinger

Under **🔎 Udforsk → 📜 Folketællinger** kan du lægge folketællinger ind, som du selv har hentet hos Rigsarkivet på [Folk i Fortiden](https://folkifortiden.dk/download-grunddata/) (1787–1901, et sogn, et amt eller hele landet).

- Programmet foreslår, hvilke sogne og år du skal hente først ud fra dit træ.
- Filen kan være `.csv`, `.txt` eller en `.zip` med flere. Kolonnerne genkendes af sig selv, og du kan rette dem, før filen læses ind.
- Søg på et efternavn alene, og få alle husstande med navnet, også med gammel stavemåde (Fløjborg/Fløiborg).
- Både den automatiske søgning og »Søg overalt« leder i dem. Fund vises med **hele husstanden**, og står der familie, du allerede har i træet, tæller det med i sikkerheden.
- Godkender du et fund, gemmes folketællingen som kilde, og forældre, ægtefælle og børn i husstanden kommer som nye forslag. Plejebørn, tjenestefolk og svigerfamilie bliver ikke foreslået.
- Filerne ligger kun i din Home Assistant (`/config/stamtrae/folketaelling.db`). Rigsarkivets vilkår: kun privat brug, undervisning og forskning, og data må ikke gives videre.

Link-Lives må ikke gennemsøges af programmer, så der er kun en knap til siden.

## Programmet udforsker selv

Hver 6. time gennemgår programmet træet fra dig og opad. Det sker også lige efter, at du har godkendt noget.

1. For hver **afdød** person søges der i alle kilderne. Der søges også med gamle stavemåder (Christen/Kresten/Christian), -datter og -sen, faderens navn og navnet som gift. Mangler fødselsåret, bruges familiens årstal til et skøn.
2. Et fund bliver et **forslag** med en sikkerhed i procent og en begrundelse, fx »fødselsdagen passer på dagen«. Er det et almindeligt navn som Jens Pedersen, står der en advarsel.
3. Godkender du, at det er den samme person, hentes forældre, ægtefæller og børn derfra som nye forslag. Kender WikiTree flere generationer, får du også **hele grenen** (op til 8 generationer) som ét forslag.
4. Intet kommer ind i træet uden godkendelse, og en gren overskriver aldrig en person, der allerede står på pladsen. Afviste forslag kommer ikke igen.

Levende personer søges der ikke efter. Det kan slås fra under ⚙️, men det anbefales ikke.

### Arkiver du selv søger i
Ved hver person og hver søgning er der knapper til **Link-Lives, FamilySearch, Danish Family Search, Arkivalieronline, Geni, MyHeritage, Københavns Stadsarkiv, Mediestream, Arkiv.dk, Udvandrerarkivet, Find a Grave** m.fl. Navnet er udfyldt der, hvor siden tillader det. Ellers kopieres navnet, så du kan sætte det ind i søgefeltet.

### Var det den forkerte?

Åbn personen, og tryk **✂️ Det er ikke den samme på WikiTree** (eller Wikidata). Så fjernes koblingen, fundet bliver ikke foreslået igen, og du kan slette de personer, der kom ind i træet på grund af den. Personer, du selv har lagt ind, eller som har andre kilder, noter eller foto, bliver aldrig foreslået slettet. Der gemmes en kopi af træet først.

For at undgå det sammenlignes et fund på WikiTree med den familie, du kender. Er børnene nogle andre, falder sikkerheden, og kan alderen ikke passe (fx en mor på 9 år), står der en advarsel. Et enkelt almindeligt fornavn, der går igen (fx barnet Rasmus), tæller næsten ikke. På kortet under ✅ Godkend står **ægtefælle, børn og forældre side om side** for dit træ og WikiTree, så du selv kan se, om det er den samme familie. Dem, der passer, har et ✓.

Navn og årstal alene er ikke nok til at komme i køen. Et fund bliver sorteret fra, hvis fødselsdagen, faren, moren, ægtefællen eller fornavnene er nogle andre, eller hvis intet andet end navn og årstal passer. Der skal være mindst én ting mere, fx den præcise dag, sognet, familien eller et sjældent efternavn. Søger du selv på en person, ser du stadig alle fund.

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
- Før hver import, og før en hel gren tilføjes, gemmes en kopi af træet, så du kan gendanne det.

## Handlinger

Til automationer og til hjælp udefra. De kræver en administrator.

- `stamtrae.hent` giver alle personer i kort form med navne, årstal, noter og bånd.
- `stamtrae.afkobl` fjerner en forkert kobling til en kilde og de personer, der kom med den. Med `kun_vis` ses de først.
- `stamtrae.tilfoej` lægger nye personer, bånd og rettelser ind. Alt tjekkes først, og der gemmes en kopi af træet, som kan gendannes under ⚙️.
- `stamtrae.slet` sletter personer, der ikke hører til i træet. Der gemmes en kopi af træet først.
- `stamtrae.afvis` afviser forslag ud fra deres id. Træet bliver ikke ændret.
- `stamtrae.steder` viser, hvor stederne fra træet ligger på kortet, og kan slå dem op, der mangler.

## Installation

1. Markedsplads (HACS) → ⋮ → **Brugerdefinerede repositories** → tilføj `https://github.com/amigoogfutte/Stamtrae` som type **Integration**.
2. Installer **Stamtræ** og genstart Home Assistant.
3. Indstillinger → Enheder og tjenester → **Tilføj integration** → *Stamtræ*.
4. Åbn **Stamtræ** i sidemenuen, eller gå til `https://<din-home-assistant>/stamtrae-start`.
   På iPhone: åbn adressen i Safari → Del → **Føj til hjemmeskærm**.

## Data

- Træet ligger i `/config/stamtrae/stamtrae.json`, og fotos ligger i `/config/stamtrae/fotos/`. Begge kommer med i Home Assistants backup.
- Til kilderne sendes kun navn, år og sted (til WikiTree også forældrenes fornavne) på **afdøde** personer, når programmet selv søger, og højst ét opslag i sekundet pr. side. Søger du selv, sendes det, du skriver.
- Til kortet sendes stednavnene fra træet (uden navne på personer) til OpenStreetMap, højst ét i sekundet, og svaret gemmes i `/config/stamtrae/steder.json`. Kortbilledet hentes fra CARTO.
- »Tjek om kilderne svarer« spørger kun efter H.C. Andersen.
