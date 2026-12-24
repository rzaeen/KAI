import { describe, expect, it } from "vitest";
import {
  ambiguousSkillNames, catalogRowKey, dedupeRevokedWarnings, dedupeSkills, dedupeSkillsByName,
  mergeRevokedWarnings, normalizeSkillPath, realSkillPath, revokedTargetLabel, revokedWarningKey, skillIdentity, targetForSkill,
} from "../lib/skills";
import type { RevokedSkill, SkillSummary } from "../types";

function skill(overrides: Partial<SkillSummary> = {}): SkillSummary {
  return {
    name: "same-skill",
    version: "1.0.0",
    description: "desc",
    tools: [],
    dependencies: [],
    author: "KAI",
    license: "Apache-2.0",
    path: "/data/skills/same-skill",
    source: "local",
    source_trusted: true,
    ...overrides,
  };
}

describe("skill deduplication helpers", () => {
  it("normalizes real folder paths across Windows separators, trailing slashes and case", () => {
    expect(normalizeSkillPath("C:\\Skills\\Alpha\\same-skill\\")).toBe("c:/skills/alpha/same-skill");
    expect(normalizeSkillPath("c://skills//alpha/same-skill/./")).toContain("c:/skills/alpha/same-skill");
    expect(skillIdentity(skill({ path: "C:\\Skills\\Alpha\\same-skill" })))
      .toBe(skillIdentity(skill({ path: "c:/skills/alpha/same-skill/" })));
  });

  it("prefers real_path / realpath from the server over path when present", () => {
    const row = skill({
      path: "/symlink/skills/same-skill",
      real_path: "/real/skills/same-skill",
    }) as SkillSummary & { real_path?: string };
    expect(realSkillPath(row)).toBe("/real/skills/same-skill");
    const row2 = { ...skill({ path: "/symlink/a" }), realpath: "D:\\Real\\a" } as SkillSummary & { realpath?: string };
    expect(realSkillPath(row2)).toBe("D:\\Real\\a");
    expect(targetForSkill(row2, new Set(["same-skill"])).path).toBe("D:\\Real\\a");
  });

  it("dedupes rows by name + real folder, keeps distinct real folders and drops rows without names", () => {
    const dup1 = skill({ path: "C:\\skills\\shared\\same-skill" });
    const dup2 = skill({ path: "c:/skills/shared/same-skill/" });
    const other = skill({ path: "D:\\skills\\other\\same-skill" });
    const unnamed = skill({ name: "" });
    expect(dedupeSkills([dup1, dup2, other, unnamed])).toEqual([dup1, other]);
    // Without a path, identity falls back to name only.
    const noPath1 = skill({ path: "" });
    const noPath2 = skill({ path: "", description: "second" });
    expect(dedupeSkills([noPath1, noPath2])).toEqual([noPath1]);
  });

  it("keeps distinct revocation reasons while collapsing exact duplicate warnings", () => {
    const warnings: RevokedSkill[] = [
      { name: "risky-skill", reason: "first reason", revoked_at: "2026-12-20", versions: ["1.0.0"] },
      { name: "risky-skill", reason: "first reason", revoked_at: "2026-12-20", versions: ["1.0.0"] },
      { name: "risky-skill", reason: "second reason", revoked_at: "2026-12-21", versions: ["1.1.0"] },
    ];
    expect(dedupeRevokedWarnings(warnings)).toHaveLength(2);
    expect(revokedWarningKey(warnings[0])).toBe(revokedWarningKey(warnings[1]));
    expect(revokedWarningKey(warnings[0])).not.toBe(revokedWarningKey(warnings[2]));

    // Source-only revocations (no skill name) are warnings too, not dropped.
    const sourceA: RevokedSkill = { name: "", reason: "blocked repo", repos: ["acme/evil-skill"] };
    const sourceB: RevokedSkill = { name: "", reason: "blocked repo", repos: ["other/evil-skill"] };
    const sourceDup: RevokedSkill = { name: "", reason: "blocked repo", repos: ["acme/evil-skill"] };
    const sourceMerged = dedupeRevokedWarnings([sourceA, sourceB, sourceDup]);
    expect(sourceMerged).toHaveLength(2);
    expect(sourceMerged.map(revokedTargetLabel)).toEqual(["acme/evil-skill", "other/evil-skill"]);
    expect(revokedWarningKey(sourceA)).not.toBe(revokedWarningKey(sourceB));
  });

  it("merges row-flagged revocations into warnings, adds missing ones and keeps distinct reasons", () => {
    const rows = [
      skill({ name: "row-revoked", revoked: true, revocation_reason: "row reason" }),
      skill({ name: "server-revoked", revoked: true, revocation_reason: "row extra reason" }),
      skill({ name: "server-revoked", revoked: true, revocation_reason: "server reason" }),
    ];
    const merged = mergeRevokedWarnings(
      [{ name: "server-revoked", reason: "server reason" }],
      rows,
    );
    expect(merged.map((entry) => `${entry.name}:${entry.reason}`)).toEqual([
      "server-revoked:server reason",
      "row-revoked:row reason",
      "server-revoked:row extra reason",
    ]);
  });

  it("keeps revoked catalog rows with distinct reasons and names ambiguous real folders", () => {
    const revokedA = skill({ name: "bad", revoked: true, revocation_reason: "reason A", path: "/a/bad" });
    const revokedB = skill({ name: "bad", revoked: true, revocation_reason: "reason B", path: "/a/bad" });
    expect(dedupeSkills([revokedA, revokedA, revokedB])).toEqual([revokedA, revokedB]);
    expect(catalogRowKey(revokedA)).not.toBe(catalogRowKey(revokedB));

    const dupA = skill({ name: "dup", path: "/a/dup" });
    const dupB = skill({ name: "dup", path: "/b/dup" });
    const unique = skill({ name: "unique", path: "/a/unique" });
    const ambiguous = ambiguousSkillNames([dupA, dupB, unique, skill({ name: "dup", path: "/a/dup" })]);
    expect(Array.from(ambiguous)).toEqual(["dup"]);
    expect(targetForSkill(dupA, ambiguous).path).toBe("/a/dup");
    expect(targetForSkill(dupB, ambiguous).path).toBe("/b/dup");
    expect(targetForSkill(unique, ambiguous).path).toBeUndefined();
    expect(dedupeSkillsByName([dupA, dupB, unique])).toEqual([dupA, unique]);
  });
});
