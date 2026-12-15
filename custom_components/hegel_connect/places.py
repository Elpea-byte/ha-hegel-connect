"""The place numbers of Airable, the radio directory in the amplifier, by country code (ISO 3166-1 alpha-2).

Read from the By Location list of an H150 on 2026-12-15. An unknown number is harmless: the amplifier then
answers with an empty list or an error, and the search goes on without the country.
"""

from __future__ import annotations

AIRABLE_PLACES: dict[str, str] = {
    "AD": "5050060213077814",  # Andorra
    "AE": "4948468977585435",  # UAE
    "AF": "6658235696144403",  # Afghanistan
    "AG": "5587037829216570",  # Antigua and Barbuda
    "AI": "2206041994038969",  # Anguilla
    "AL": "4983743957243860",  # Albania
    "AM": "6312074616085739",  # Armenia
    "AO": "7066679861396552",  # Angola
    "AR": "4379511806648225",  # Argentina
    "AS": "1188623226713389",  # American Samoa
    "AT": "3803835391998291",  # Austria
    "AU": "2536573544610292",  # Australia
    "AW": "4476027368102223",  # Aruba
    "AX": "3687923704273999",  # Åland
    "AZ": "7976439389865846",  # Azerbaijan
    "BA": "4962360724806786",  # Bosnia and Herzegovina
    "BB": "2538530379533767",  # Barbados
    "BD": "9995999305043371",  # Bangladesh
    "BE": "9617455659899862",  # Belgium
    "BF": "4138269028626382",  # Burkina Faso
    "BG": "2953547008801251",  # Bulgaria
    "BH": "3294425570406020",  # Bahrain
    "BI": "3101988401729613",  # Burundi
    "BJ": "5260710331145674",  # Benin
    "BL": "5786634442396462",  # Saint Barthélemy
    "BM": "4250296181999147",  # Bermuda
    "BN": "1628312029875815",  # Brunei
    "BO": "7466762349009515",  # Bolivia
    "BQ": "1230960081331431",  # Bonaire
    "BR": "7501398522872478",  # Brazil
    "BS": "2516822562087327",  # Bahamas
    "BT": "5179429063107819",  # Bhutan
    "BW": "7103860391303898",  # Botswana
    "BY": "6385471057146788",  # Belarus
    "BZ": "8143378180451692",  # Belize
    "CA": "3415935011580586",  # Canada
    "CC": "3452150922734290",  # Cocos [Keeling] Islands
    "CD": "4732546558603645",  # Democratic Republic of the Congo
    "CF": "6795446818228812",  # Central African Republic
    "CG": "3640774149447680",  # Congo
    "CH": "7536381950601936",  # Switzerland
    "CI": "8332020362839104",  # Ivory Coast
    "CK": "7116801521740854",  # Cook Islands
    "CL": "1224305659066885",  # Chile
    "CM": "6308459752704949",  # Cameroon
    "CN": "2079162246547639",  # China
    "CO": "2762836038600653",  # Colombia
    "CR": "6304459061939270",  # Costa Rica
    "CU": "1696617910638451",  # Cuba
    "CV": "5901105067227036",  # Cape Verde
    "CW": "8258006070740522",  # Curaçao
    "CX": "3991043481044471",  # Christmas Island
    "CY": "8003093468956650",  # Cyprus
    "CZ": "3518716401886195",  # Czech Republic
    "DE": "8777677923440934",  # Germany
    "DK": "4147028435952962",  # Denmark
    "DM": "6244440276641399",  # Dominica
    "DO": "2484349736478179",  # Dominican Republic
    "DZ": "1648426958825439",  # Algeria
    "EC": "7761262838728727",  # Ecuador
    "EE": "6663778799585999",  # Estonia
    "EG": "4808061182033271",  # Egypt
    "ER": "3049249856732786",  # Eritrea
    "ES": "2951439362484962",  # Spain
    "ET": "7281058245804162",  # Ethiopia
    "FI": "5501400779467076",  # Finland
    "FJ": "6683985921088607",  # Fiji
    "FK": "4076505064032972",  # Falkland Islands
    "FM": "8142174933105708",  # Micronesia
    "FO": "4220367875881493",  # Faroe Islands
    "FR": "2408525426872074",  # France
    "GA": "5258976454846561",  # Gabon
    "GB": "4444673534948379",  # UK
    "GD": "7716985179577024",  # Grenada
    "GE": "6338138701394201",  # Georgia
    "GF": "6207509573549033",  # French Guiana
    "GG": "4021444241516292",  # Guernsey
    "GH": "7034756612032653",  # Ghana
    "GI": "2108614640776068",  # Gibraltar
    "GL": "2279450316447764",  # Greenland
    "GM": "1025800097268074",  # Gambia
    "GN": "9111708109732718",  # Guinea
    "GP": "4798166718333960",  # Guadeloupe
    "GR": "1365097760688513",  # Greece
    "GT": "5047918297350407",  # Guatemala
    "GU": "2849447497166693",  # Guam
    "GW": "8593622117303313",  # Guinea-Bissau
    "GY": "2809181140270084",  # Guyana
    "HK": "8513226296752692",  # Hong Kong
    "HN": "6674304374493659",  # Honduras
    "HR": "1562476157676428",  # Croatia
    "HT": "5353122661821544",  # Haiti
    "HU": "3955362620297819",  # Hungary
    "ID": "6063876937143505",  # Indonesia
    "IE": "2037108582910150",  # Ireland
    "IL": "7031867684330792",  # Israel
    "IM": "4206051870249212",  # Isle of Man
    "IN": "5257476458791644",  # India
    "IQ": "8465028325095774",  # Iraq
    "IR": "8702149993740023",  # Iran
    "IS": "6157378290779889",  # Iceland
    "IT": "4803167030680925",  # Italy
    "JE": "4909659567289055",  # Jersey
    "JM": "9178822536487133",  # Jamaica
    "JO": "1837923642713576",  # Jordan
    "JP": "6018274208065123",  # Japan
    "KE": "1458272852934897",  # Kenya
    "KG": "1863723739981651",  # Kyrgyzstan
    "KH": "5129982317797840",  # Cambodia
    "KI": "5256439571268857",  # Kiribati
    "KM": "9667201764881612",  # Comoros
    "KN": "5495080082677305",  # Saint Kitts and Nevis
    "KP": "3201634729746729",  # North Korea
    "KR": "4715120062232018",  # South Korea
    "KW": "7344527579843999",  # Kuwait
    "KY": "1795256847050041",  # Cayman Islands
    "KZ": "6524301202502102",  # Kazakhstan
    "LA": "5857753880787641",  # Laos
    "LB": "4196940146386623",  # Lebanon
    "LC": "3198605576995760",  # Saint Lucia
    "LI": "6420230038464070",  # Liechtenstein
    "LK": "8550062808208168",  # Sri Lanka
    "LR": "6153968197293580",  # Liberia
    "LS": "2484106975607574",  # Lesotho
    "LT": "9587171391118319",  # Lithuania
    "LU": "3185835881624371",  # Luxembourg
    "LV": "5690158850047738",  # Latvia
    "LY": "4844647854100913",  # Libya
    "MA": "1626228992827236",  # Morocco
    "MC": "4155187175143510",  # Monaco
    "MD": "3546797847840935",  # Moldova
    "ME": "6783607287798078",  # Montenegro
    "MF": "7958354205824436",  # Saint Martin
    "MG": "7456457419320942",  # Madagascar
    "MH": "5962429824285210",  # Marshall Islands
    "MK": "8796277852728964",  # North Macedonia
    "ML": "3474731627386063",  # Mali
    "MM": "6420702677220107",  # Myanmar [Burma]
    "MN": "9660001592710615",  # Mongolia
    "MO": "7604713949374855",  # Macao
    "MP": "1677142248488962",  # Northern Mariana Islands
    "MQ": "9327203357592226",  # Martinique
    "MR": "3099794032052159",  # Mauritania
    "MS": "3878776978235692",  # Montserrat
    "MT": "4042323424015194",  # Malta
    "MU": "9444321611896158",  # Mauritius
    "MV": "4674033825285733",  # Maldives
    "MW": "9566624626517297",  # Malawi
    "MX": "5302075492683798",  # Mexico
    "MY": "7870973971672357",  # Malaysia
    "MZ": "2765230207704007",  # Mozambique
    "NA": "1722305531147867",  # Namibia
    "NC": "6421036779880524",  # New Caledonia
    "NE": "7919198404997588",  # Niger
    "NG": "6008208175189794",  # Nigeria
    "NI": "1105034290812909",  # Nicaragua
    "NL": "7896571360994131",  # Netherlands
    "NO": "9852856029290707",  # Norway
    "NP": "1731263283640146",  # Nepal
    "NR": "2051758536137640",  # Nauru
    "NU": "3399653877131641",  # Niue
    "NZ": "7514870571438224",  # New Zealand
    "OM": "9010112746153028",  # Oman
    "PA": "9856111296452583",  # Panama
    "PE": "3477300395723432",  # Peru
    "PF": "7806390598881990",  # French Polynesia
    "PG": "3330842928029597",  # Papua New Guinea
    "PH": "8898003072943539",  # Philippines
    "PK": "7466392191592605",  # Pakistan
    "PL": "9935556877404452",  # Poland
    "PM": "9575145325623454",  # Saint Pierre and Miquelon
    "PR": "3035350909456611",  # Puerto Rico
    "PS": "3453922303859144",  # Palestine
    "PT": "9835918977390976",  # Portugal
    "PY": "7127956133335829",  # Paraguay
    "QA": "9402543603908272",  # Qatar
    "RE": "6781748018227518",  # Réunion
    "RO": "4998930105008185",  # Romania
    "RS": "2167773811612278",  # Serbia
    "RU": "7504053549375386",  # Russia
    "RW": "1419966889079660",  # Rwanda
    "SA": "9086972220800818",  # Saudi Arabia
    "SB": "9710466060321779",  # Solomon Islands
    "SC": "6428175064269454",  # Seychelles
    "SD": "9192006511613728",  # Sudan
    "SE": "7607037421315909",  # Sweden
    "SG": "6281031093560160",  # Singapore
    "SH": "9923269795253874",  # Saint Helena
    "SI": "8658795961644501",  # Slovenia
    "SK": "7438140370883048",  # Slovakia
    "SL": "7668908707797528",  # Sierra Leone
    "SM": "8536796271335334",  # San Marino
    "SN": "9915440766606481",  # Senegal
    "SO": "5475299306679517",  # Somalia
    "SR": "1867639199364930",  # Suriname
    "SS": "8813443843740971",  # South Sudan
    "ST": "2941691498272121",  # São Tomé and Príncipe
    "SV": "1803196076769381",  # El Salvador
    "SX": "8388589169364423",  # Sint Maarten
    "SY": "8735287051647902",  # Syria
    "SZ": "3838546986225993",  # Swaziland
    "TC": "1842511473223567",  # Turks and Caicos Islands
    "TD": "8571206029038877",  # Chad
    "TG": "7970467606559397",  # Togo
    "TH": "7973749637138099",  # Thailand
    "TJ": "2099967525806278",  # Tajikistan
    "TK": "2969397715758532",  # Tokelau
    "TL": "9141523448750378",  # East Timor
    "TM": "8604021079372615",  # Turkmenistan
    "TN": "3389364604838192",  # Tunisia
    "TO": "8228495669551195",  # Tonga
    "TR": "8314487139694393",  # Turkey
    "TT": "8817539669107647",  # Trinidad and Tobago
    "TV": "7420502181164921",  # Tuvalu
    "TW": "5921524565201253",  # Taiwan
    "TZ": "5098570762667805",  # Tanzania
    "UA": "7343771980609745",  # Ukraine
    "UG": "4580320526845753",  # Uganda
    "UM": "3779255733359605",  # U.S. Minor Outlying Islands
    "US": "4781912351492793",  # United States
    "UY": "2249229234643280",  # Uruguay
    "UZ": "2316052004694938",  # Uzbekistan
    "VA": "4697353118099272",  # Vatican City
    "VC": "6724528541322798",  # Saint Vincent and the Grenadines
    "VE": "3183691204059869",  # Venezuela
    "VG": "3510796961840242",  # British Virgin Islands
    "VI": "8666220039594919",  # Virgin Islands (US)
    "VN": "3986887280829251",  # Vietnam
    "VU": "1899386131204664",  # Vanuatu
    "WF": "7401507095433772",  # Wallis and Futuna
    "WS": "6825434267055244",  # Samoa
    "XK": "2741897608619183",  # Kosovo
    "YE": "5972713124472648",  # Yemen
    "YT": "2143653778824955",  # Mayotte
    "ZA": "9712365215178580",  # South Africa
    "ZM": "3946462761610746",  # Zambia
    "ZW": "3243621304631233",  # Zimbabwe
}
