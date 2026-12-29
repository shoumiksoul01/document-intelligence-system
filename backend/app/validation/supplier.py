"""A message asking the supplier for a corrected Mushak 6.3, in English and Bangla.

Only problems the supplier can fix are listed. Pure function; nothing is sent anywhere.
"""
FIELD_NAMES = {"supplier_name": ("supplier name", "সরবরাহকারীর নাম"), "supplier_bin": ("supplier BIN", "সরবরাহকারীর BIN"),
               "supplier_address": ("supplier address", "সরবরাহকারীর ঠিকানা"), "customer_name": ("buyer name", "ক্রেতার নাম"),
               "customer_bin": ("buyer BIN", "ক্রেতার BIN"), "customer_address": ("buyer address", "ক্রেতার ঠিকানা")}


def _shown_bin(value: str) -> str:
    return f"{value[:9]}-{value[9:]}" if len(value) == 13 else value


def _line(code, field, inv, profile, expected_vat):
    """(English, Bangla) for one problem, or None when it is not something the supplier can correct."""
    if code == "missing_party_detail":
        en, bn = FIELD_NAMES[field]
        return f"The {en} is missing.", f"{bn} নেই।"
    if code == "bin_format":
        en, bn = FIELD_NAMES[field]
        return (f"The {en} ({inv[field]}) does not have 13 digits.",
                f"{bn} ({inv[field]}) ১৩ সংখ্যার নয়।")
    if code in ("buyer_bin_other", "buyer_bin_suffix"):
        printed, mine = _shown_bin(inv["customer_bin"]), _shown_bin(profile["bin"])
        return (f"The buyer BIN is printed as {printed}. Ours is {mine}.",
                f"ক্রেতার BIN লেখা আছে {printed}, কিন্তু আমাদের BIN {mine}।")
    if code == "vat_amount":
        rate, want, got = f"{inv['vat_rate'].normalize():f}%", f"{expected_vat:,.2f}", f"{inv['tax']:,.2f}"
        return (f"VAT at {rate} should be Tk {want}, but the challan says Tk {got}.",
                f"{rate} হারে ভ্যাট হওয়ার কথা Tk {want}, কিন্তু চালানে আছে Tk {got}।")
    if code == "sums_wrong":
        return "The figures on the challan do not add up.", "চালানের হিসাবের যোগফল মিলছে না।"
    if code == "no_date":
        return "The issue date is missing.", "ইস্যুর তারিখ নেই।"
    return None


def supplier_message(inv: dict, profile: dict, reasons: list, expected_vat=None):
    """{"en": text, "bn": text}, or None when there is nothing to ask the supplier for."""
    if any(r["code"] == "own_sale" for r in reasons):
        return None
    lines = [line for r in reasons if (line := _line(r["code"], r["field"], inv, profile, expected_vat))]
    if not lines:
        return None
    number, day = inv.get("invoice_number"), inv.get("invoice_date")
    ref_en = (f" {number}" if number else "") + (f" dated {day.day} {day:%B %Y}" if day else "")
    ref_bn = (f" নং {number}" if number else "") + (f" (তারিখ {day:%d/%m/%Y})" if day else "")
    name = (profile or {}).get("company_name")
    sign = f"\n{name}" if name else ""
    en = (f"Hello,\nYour Mushak 6.3 challan{ref_en} needs a correction before we can claim the VAT:\n"
          + "".join(f"- {e}\n" for e, _ in lines) + "Please send us a corrected Mushak 6.3. Thank you." + sign)
    bn = (f"আসসালামু আলাইকুম,\nআপনাদের মূসক-৬.৩ চালান{ref_bn}-এর ভ্যাট রেয়াত নিতে নিচের সংশোধন দরকার:\n"
          + "".join(f"- {b}\n" for _, b in lines) + "অনুগ্রহ করে সংশোধিত মূসক-৬.৩ পাঠাবেন। ধন্যবাদ।" + sign)
    return {"en": en, "bn": bn}
