import { useLang } from "./i18n";

/** Greek names of the 80 things the model knows; English is what the backend sends. */
const GREEK: Record<string, string> = {
  person: "άνθρωπος", bicycle: "ποδήλατο", car: "αυτοκίνητο", motorcycle: "μηχανή", airplane: "αεροπλάνο",
  bus: "λεωφορείο", train: "τρένο", truck: "φορτηγό", boat: "βάρκα", "traffic light": "φανάρι",
  "fire hydrant": "πυροσβεστικός κρουνός", "stop sign": "πινακίδα στοπ", "parking meter": "παρκόμετρο",
  bench: "παγκάκι", bird: "πουλί", cat: "γάτα", dog: "σκύλος", horse: "άλογο", sheep: "πρόβατο",
  cow: "αγελάδα", elephant: "ελέφαντας", bear: "αρκούδα", zebra: "ζέβρα", giraffe: "καμηλοπάρδαλη",
  backpack: "σακίδιο", umbrella: "ομπρέλα", handbag: "τσάντα", tie: "γραβάτα", suitcase: "βαλίτσα",
  frisbee: "φρίσμπι", skis: "σκι", snowboard: "σνόουμπορντ", "sports ball": "μπάλα", kite: "χαρταετός",
  "baseball bat": "ρόπαλο", "baseball glove": "γάντι του μπέιζμπολ", skateboard: "σκέιτμπορντ",
  surfboard: "σανίδα του σερφ", "tennis racket": "ρακέτα", bottle: "μπουκάλι", "wine glass": "ποτήρι κρασιού",
  cup: "φλιτζάνι", fork: "πιρούνι", knife: "μαχαίρι", spoon: "κουτάλι", bowl: "μπολ", banana: "μπανάνα",
  apple: "μήλο", sandwich: "σάντουιτς", orange: "πορτοκάλι", broccoli: "μπρόκολο", carrot: "καρότο",
  "hot dog": "χοτ ντογκ", pizza: "πίτσα", donut: "ντόνατ", cake: "τούρτα", chair: "καρέκλα",
  couch: "καναπές", "potted plant": "φυτό σε γλάστρα", bed: "κρεβάτι", "dining table": "τραπέζι",
  toilet: "τουαλέτα", tv: "οθόνη", laptop: "λάπτοπ", mouse: "ποντίκι υπολογιστή", remote: "τηλεχειριστήριο",
  keyboard: "πληκτρολόγιο", "cell phone": "κινητό", microwave: "φούρνος μικροκυμάτων", oven: "φούρνος",
  toaster: "τοστιέρα", sink: "νεροχύτης", refrigerator: "ψυγείο", book: "βιβλίο", clock: "ρολόι",
  vase: "βάζο", scissors: "ψαλίδι", "teddy bear": "αρκουδάκι", "hair drier": "σεσουάρ",
  toothbrush: "οδοντόβουρτσα",
};

export function objectName(label: string): string {
  const name = (useLang.getState().lang === "el" && GREEK[label]) || label;
  return name.charAt(0).toLocaleUpperCase() + name.slice(1);
}
