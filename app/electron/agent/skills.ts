/**
 * Skill registry
 *
 * 採用 Claude Skills 慣例：每個 skill 是個資料夾，裡面的 SKILL.md 帶 YAML frontmatter。
 *
 *   skills/
 *   ├── <skill-name>/
 *   │   └── SKILL.md          --- name / description / body ---
 *   └── ...
 *
 * esbuild 的 `.md` loader 會把整份 SKILL.md 以字串形式 bundle 進來。這裡
 * parseSkillMd() 把 YAML frontmatter 跟 body 拆開——frontmatter 的
 * name/description 放進 registry（以後做 loadSkill 時要用），body 才是真正
 * 給 LLM 看的指引。
 *
 * 新增 skill 步驟：
 *   1. 建 skills/<new-name>/SKILL.md，帶 name/description frontmatter
 *   2. 在下方 SKILLS 陣列 import 並加一筆
 */
import dataAnalysisRaw from "./skills/data-analysis/SKILL.md";
import buildMasterTableRaw from "./skills/build-master-table/SKILL.md";

export interface Skill {
  /** 對應 frontmatter.name（也是資料夾名） */
  name: string;
  /** 對應 frontmatter.description，供未來 loadSkill 做 catalog */
  description: string;
  /** 去除 frontmatter 後的 Markdown body，實際送進 LLM 的內容 */
  content: string;
}

interface ParsedSkill {
  name: string;
  description: string;
  content: string;
}

/**
 * 簡易 YAML frontmatter parser（只處理 `key: value` 一行一筆）。
 * 不引入完整 yaml package；我們的 skill frontmatter 只有 name / description
 * 兩個單行欄位，這樣夠了。
 */
function parseSkillMd(raw: string): ParsedSkill {
  const match = raw.match(/^---\n([\s\S]*?)\n---\n([\s\S]*)$/);
  if (!match) {
    // 沒 frontmatter → 退回把整份當 content
    return { name: "", description: "", content: raw };
  }
  const fm: Record<string, string> = {};
  for (const line of match[1].split("\n")) {
    const colonIdx = line.indexOf(":");
    if (colonIdx < 0) continue;
    const key = line.slice(0, colonIdx).trim();
    const value = line.slice(colonIdx + 1).trim();
    if (key) fm[key] = value;
  }
  return {
    name: fm.name ?? "",
    description: fm.description ?? "",
    content: match[2].trim(),
  };
}

function makeSkill(raw: unknown): Skill {
  const parsed = parseSkillMd(String(raw));
  return {
    name: parsed.name,
    description: parsed.description,
    content: parsed.content,
  };
}

export const SKILLS: Skill[] = [
  makeSkill(dataAnalysisRaw),
  makeSkill(buildMasterTableRaw),
];

/**
 * 目前所有 skill 都 always-on。未來若做 loadSkill 動態載入，改這裡：
 * 系統 prompt 只放 description 目錄，LLM 呼叫 `loadSkill(name)` tool 才回傳
 * 對應 skill.content。
 */
export function getActiveSkills(): Skill[] {
  return SKILLS;
}
