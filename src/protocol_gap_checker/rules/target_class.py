# Copyright (C) 2026 Amit Benbenishty
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Copied without change from the audit kit's scripts/target_class.py (frozen kit of
# 2026-11-30, sha256 e9a73919270907a8815874386d7fb645e84ca9c237a499ff9bd66f1a1ac500db), apart from these header lines and the removed shebang, so the
# checker decides "permeabilisation not needed" exactly as the paper does (kit normalize.py
# `_applicable`, perm_applicability == "not_needed"). The docstring and comments are the kit's.
"""Where does the antigen live — on the cell surface, or inside it?

WHY THIS EXISTS. `permeabilization` is not a property of the technique, it is a property of
the TARGET: you permeabilise when the epitope is inside the cell, and you do not when it is
on the surface. Pooling them is what produced a permeabilization figure of 29% - dominated by
124 IHC applications where the step mostly does not exist, and by surface-marker flow panels
where it must not. Rami's framing, 2026-09-16: "permeabilization isn't always essential, but
when intracellular staining it is essential."

Four classes:
  surface        the epitope is on the outside of an intact cell; no permeabilisation needed
  intracellular  nuclear, cytoplasmic, mitochondrial, secreted-and-retained; it is needed
  either         genuinely both - the same antigen is stained either way depending on the
                 question (CD68 on macrophages, CD3 in fixed tissue, LC3 in cells)
  unclear        not classified. Every statistic that depends on this one is marked uncertain
                 rather than guessed.

The rules are deliberately explicit and auditable rather than clever: an antibody-target
ontology is a scientific judgement, and the whole list goes to Rami for review with the
evidence that assigned each one.
"""
from __future__ import annotations
import re

# ---------------------------------------------------------------- explicit membership
# Surface antigens that are NOT a plain CD number, or that the CD rule would get wrong.
SURFACE = {
    "epcam", "pdl1", "pdl2", "pd1", "ctla4", "lag3", "tim3", "tigit", "icos", "ox40", "gitr",
    "her2", "erbb2", "egfr", "erbb3", "met", "cmet", "vegfr2", "kdr", "pdgfra", "pdgfrb",
    "ecadherin", "ncadherin", "vecadherin", "pcadherin", "cadherin", "integrinb1",
    "integrina5", "integrinav", "icam1", "vcam1", "selectin", "psgl1", "mcam", "muc1",
    "muc18", "trop2", "tacstd2", "nectin4", "b7h3", "b7h4", "cd276", "hla", "hladr",
    "hlaabc", "mhci", "mhcii", "h2kb", "h2db", "h2kd", "iab", "nk11", "nkp46", "ncr1",
    "klrg1", "ly6g", "ly6c", "ly6a", "gr1", "f480", "adgre1", "tcrb", "tcrgd", "tcrvb",
    "sca1", "ckit", "kit", "flt3", "il7ra", "il2rb", "ifnar1", "ifngr1", "tnfr1", "tnfr2",
    "fas", "trailr", "dr5", "dr4", "notch1", "notch2", "jagged1", "dll4", "lrp1", "lrp6",
    "tfrc", "transferrinreceptor", "asgr1", "podoplanin", "pdpn", "d240", "endoglin",
    "thy1", "ter119", "b220", "ptprc", "siglecf", "siglech", "csf1r", "ccr2", "ccr7",
    "cxcr2", "cxcr4", "cxcr5", "cx3cr1", "s1pr1", "gpc3", "msln", "mesothelin", "folr1",
    "psma", "folh1", "cd73nt5e", "nt5e", "entpd1", "slamf7", "bcma", "tnfrsf17", "gd2",
    "ganglioside", "ephb4", "epha2", "axl", "ror1", "ror2", "ryk", "plexin", "neuropilin",
    "nrp1", "robo1", "dcc", "alk", "ret", "insr", "igf1r", "vldlr", "sdc1", "syndecan",
    "cd340", "clec9a", "clec7a", "tlr2", "tlr4", "cd3e", "cd3d", "cd3g", "tcra",
    # The lineage markers. Surface proteins; reaching them needs no permeabilisation.
    "cd4", "cd8", "cd8a", "cd8b", "cd45", "ptprccd45", "cd452", "cd451", "cd11b", "cd11c",
    "cd14", "cd19", "cd20", "cd56", "ncam1", "cd31", "pecam1", "cd34", "cd44", "cd25",
    "cd27", "cd28", "cd38", "cd40", "cd40l", "cd62l", "sell", "cd69", "cd73", "cd79a",
    "cd80", "cd86", "cd90", "cd103", "cd127", "cd133", "prom1", "cd16", "cd32", "cd64",
    "cd47", "cd24", "cd49f", "itga6", "cd105", "cd106", "cd117", "cd123", "cd135",
}

# Intracellular antigens: nuclear, cytoplasmic, cytoskeletal, mitochondrial, secreted-but-
# retained by a transport inhibitor (the standard intracellular cytokine stain).
INTRACELLULAR = {
    "gapdh", "actin", "betaactin", "bactin", "alphatubulin", "tubulin", "vinculin",
    "lamin", "laminb1", "lamina", "histoneh3", "h3", "h2ax", "gammah2ax", "h3k27ac",
    "h3k4me3", "h3k9me3", "h3k27me3", "ki67", "mki67", "p53", "tp53", "p21", "cdkn1a",
    "p16", "cdkn2a", "p27", "rb", "rb1", "myc", "cmyc", "nmyc", "mycn", "foxp3", "tbet",
    "tbx21", "gata3", "rorgt", "rorc", "eomes", "tcf1", "tcf7", "sox2", "sox9", "oct4",
    "nanog", "snail", "snai1", "slug", "snai2", "twist", "twist1", "zeb1", "zeb2",
    "vimentin", "cytokeratin", "ck5", "ck8", "ck14", "ck18", "ck19", "panck", "krt5",
    "krt8", "krt14", "krt18", "krt19", "gfap", "nestin", "tuj1", "map2", "synaptophysin",
    "chromogranina", "ascl1", "neund", "neun", "s100", "s100a4", "sma", "asma", "acta2",
    "desmin", "calponin", "caspase3", "cleavedcaspase3", "caspase7", "caspase8",
    "caspase9", "parp", "cleavedparp", "bcl2", "bclxl", "bax", "bak", "bid", "mcl1",
    "bim", "puma", "noxa", "lc3", "lc3b", "p62", "sqstm1", "beclin1", "atg5", "atg7",
    "atg12", "ulk1", "mtor", "raptor", "rictor", "akt", "erk", "erk12", "mek", "raf",
    "braf", "jnk", "p38", "stat1", "stat3", "stat5", "stat6", "smad2", "smad3", "smad4",
    "nfkb", "p65", "rela", "ikba", "irf3", "irf7", "sting", "tmem173", "cgas", "tbk1",
    "hif1a", "hif2a", "vhl", "pten", "pi3k", "p110", "p85", "gsk3b", "betacatenin",
    "ctnnb1", "yap", "yap1", "taz", "wwtr1", "tead", "ezh2", "suz12", "bmi1", "brd4",
    "hdac1", "hdac2", "hdac6", "dnmt1", "dnmt3a", "tet2", "idh1", "idh2", "atm", "atr",
    "chk1", "chk2", "brca1", "brca2", "rad51", "53bp1", "mlh1", "msh2", "msh6", "pms2",
    "pcna", "mcm2", "cyclind1", "ccnd1", "cyclinb1", "ccnb1", "cyclina2", "ccna2", "cdk1",
    "cdk2", "cdk4", "cdk6", "aurka", "aurkb", "plk1", "survivin", "birc5", "ifn", "ifng",
    "ifngamma", "tnf", "tnfa", "il2", "il4", "il6", "il10", "il17", "il17a", "granzymeb",
    "gzmb", "perforin", "prf1", "tgfb", "ubiquitin", "sumo", "flag", "ha", "myctag",
    "histag", "gsttag", "gfp", "rfp", "mcherry", "tomm20", "cytochromec", "vdac1",
    "atp5a", "cox4", "sdha", "ndufb8", "citratesynthase", "calnexin", "calreticulin",
    "grp78", "bip", "pdi", "giantin", "gm130", "golgin", "eea1", "rab5", "rab7", "lamp1",
    "lamp2", "cathepsind", "gpx4", "acsl4", "xct", "slc7a11", "ferritin", "tfeb",
    "phalloidin", "fibronectin", "collageni", "collageniv", "lamininb",
    # Added 2026-09-16 from the corpus's own unclear list: the frequent ones that are
    # unambiguous. Enzymes and transcription factors that work inside the cell.
    "eno1", "fto", "mettl3", "mettl14", "ythdf1", "ythdf2", "alkbh5", "nat10", "usp3",
    "usp7", "usp10", "e2f1", "mdm2", "mdm4", "p63", "tp63", "p73", "erg", "etv1", "snd1",
    "impad1", "ras", "kras", "hras", "nras", "hsp70", "hsp90", "hsc70", "hspa8", "tox",
    "tcf4", "lef1", "runx1", "runx2", "gli1", "gli2", "ptch1", "smo", "axin1", "apc",
    "dvl2", "s6", "rps6", "eif4e", "eif2a", "4ebp1", "eif4ebp1", "rpl11", "rps27a",
    "nucleolin", "npm1", "fibrillarin", "sf3b1", "hnrnpa1", "srsf1", "ago2", "dicer",
    "drosha", "xrn1", "dcp1a", "edc4", "g3bp1", "g3bp2", "tia1", "pabp", "elavl1", "hur",
}

# Antigens where the ANSWER TO THE PERMEABILISATION QUESTION is genuinely ambiguous, not
# merely antigens that appear in more than one technique.
#
# The question this module answers is narrow: does reaching this epitope REQUIRE opening the
# cell? For CD4, CD8, CD45 and the rest of the lineage markers it does not - they are surface
# proteins, and staining one in a tissue section does not need a permeabilisation step either.
# Those belong in SURFACE, not here. What belongs here is the short list of antigens that are
# substantially intracellular even though they carry a CD number: the lysosomal and endosomal
# macrophage markers, and CD3, whose epsilon chain is routinely stained on a cytoplasmic
# epitope in fixed tissue.
EITHER = {
    "cd68", "cd163", "cd206", "mrc1", "cd3", "cd138", "sdc1cd138", "cd207", "langerin",
    "cd63", "cd9", "cd81",
}

# ---------------------------------------------------------------- pattern rules
_PHOSPHO = re.compile(r"^(p|phospho|phosph)[-_]?[a-z]", re.I)
_CD = re.compile(r"^cd\d{1,3}[a-z]?\d?$", re.I)
_HISTONE = re.compile(r"^h[234][a-z]?(k\d+|$)", re.I)
_TAG = re.compile(r"^(flag|ha|myc|his|gst|mbp|v5|strep)(tag)?$", re.I)


def classify(target: str) -> tuple[str, str]:
    """(class, why). `why` names the rule, so every call is auditable."""
    t = re.sub(r"[^a-z0-9]", "", str(target or "").lower())
    if not t:
        return "unclear", "no target recorded"
    if t in EITHER:
        return "either", "on the explicit both-ways list"
    if t in SURFACE:
        return "surface", "on the explicit surface list"
    if t in INTRACELLULAR:
        return "intracellular", "on the explicit intracellular list"
    if _PHOSPHO.match(target or "") and not _CD.match(t):
        return "intracellular", "a phospho-epitope: signalling, inside the cell"
    if _HISTONE.match(t):
        return "intracellular", "a histone or histone mark: nuclear"
    if _TAG.match(t):
        return "intracellular", "an epitope tag on an expressed construct"
    if _CD.match(t):
        return "surface", "a CD number, which is a surface cluster of differentiation by definition"
    if t.endswith("r") and t.startswith(("il", "tnfr", "ifnr", "ccr", "cxcr")):
        return "surface", "a named cytokine or chemokine receptor"

    # Papers name one antigen several ways and the normaliser squeezes the punctuation out,
    # so "CD279 (PD-1)" arrives as "cd279pd1" and "CD16/CD32" as "cd16cd32". Recover the
    # components rather than losing 1,500 antibody rows to formatting. A component is used
    # only when every component that resolves agrees, so "cd16cd32" (both surface) resolves
    # and a genuinely mixed name does not.
    # CD numbers first, with a guard so "cd16cd32" does not parse as "cd16c": the optional
    # trailing letter is refused when it is the "c" of the next CD number. Then the CD spans
    # are blanked and whatever words remain are taken as the other components.
    cds = re.findall(r"cd\d{1,3}(?:[a-z](?!d\d))?", t)
    rest = re.findall(r"[a-z][a-z0-9]{3,}", re.sub(r"cd\d{1,3}[a-z]?", " ", t))
    parts = cds + rest
    seen = []
    for part in parts:
        if part in EITHER:
            seen.append(("either", part))
        elif part in SURFACE or _CD.match(part):
            seen.append(("surface", part))
        elif part in INTRACELLULAR:
            seen.append(("intracellular", part))
    kinds = {k for k, _ in seen}
    if len(kinds) == 1:
        kind = kinds.pop()
        names = ", ".join(sorted({p for _, p in seen}))
        return kind, f"resolved from the component(s) {names} in a compound name"
    if kinds:
        return "either", ("compound name whose components disagree: "
                          + "; ".join(f"{p}={k}" for k, p in seen))

    # Nuclear hormone receptors are transcription factors, not surface receptors — a common
    # trap, and ER/PR/AR are frequent in this literature.
    if re.search(r"(estrogen|oestrogen|progesterone|androgen|glucocorticoid|retinoic|"
                 r"vitamind|thyroidhormone)receptor", t) or t in {"er", "pr", "ar"}:
        return "intracellular", "a nuclear hormone receptor: a transcription factor"
    if "caspase" in t or "cleaved" in t:
        return "intracellular", "a caspase or a cleaved-fragment epitope: cytoplasmic"
    return "unclear", "not classified"


# The question only bites where the cell is INTACT. A tissue section has already been cut
# open, so "was it permeabilised" means something different there and the answer is much less
# consequential; flow cytometry and staining of whole cultured cells are where an unreached
# intracellular epitope simply fails. Rami scoped this to the flow panels; ICC and IF on
# cultured cells are the same situation and are included on that reasoning.
INTACT_CELL_APPS = {"FACS", "ICC"}


def application_class(application: dict, antibodies) -> tuple[str, list]:
    """Is permeabilization APPLICABLE to this application?

    'needed' when at least one primary requires opening the cell; 'not_needed' when every
    primary is a surface epitope; 'unclear' when any primary is unclassified or ambiguous,
    because an unknown must not silently become a denominator. Returns the per-target detail
    so every decision can be inspected.
    """
    app = str(application.get("app") or "").upper()
    abs_ = list(antibodies or [])
    mine = [a for a in abs_ if str(a.get("app") or "").upper() == app]
    pool = [a for a in (mine or abs_) if (a.get("role") or "") == "primary"]
    if not pool:
        return "unclear", []
    detail = [(a.get("target_norm") or a.get("target") or "",) + classify(
        a.get("target_norm") or a.get("target") or "") for a in pool]
    kinds = {d[1] for d in detail}
    if "intracellular" in kinds:
        return "needed", detail
    if kinds == {"surface"}:
        return "not_needed", detail
    return "unclear", detail
