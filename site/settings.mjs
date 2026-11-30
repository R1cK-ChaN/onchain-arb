export const siteUrl = new URL('https://r1ck-chan.github.io/onchain-arb/');
export const repoUrl = 'https://github.com/R1cK-ChaN/onchain-arb';

// Short menu labels and descriptions for the original three references.
export const referenceMetadata = {
  'protocol-facts': {
    en: ['Protocol facts', 'The protocol facts cited by the lessons, with permanent identifiers, sources and dates checked.'],
    zh: ['协议事实', '课程引用的协议事实，附固定编号、来源和核对日期。'],
  },
  glossary: {
    en: ['Glossary', 'Definitions of the terms used in the lessons, with links to examples and protocol facts.'],
    zh: ['术语表', '课程术语释义及其对应的实验和协议事实。'],
  },
  literature: {
    en: ['Literature', 'A survey of who earns the spread, with links to the papers, evidence labels and comparisons with the course experiments.'],
    zh: ['参考文献', '梳理不同市场的套利价差由谁赚走，列出文献、证据标签和课程实验的对照。'],
  },
};

export function referenceLabel(reference, chinese) {
  const labels = Object.hasOwn(referenceMetadata, reference.slug) && referenceMetadata[reference.slug];
  if (!chinese) return labels?.en?.[0] ?? reference.en.title;
  const title = labels?.zh?.[0] ?? (reference.zh ?? reference.en).title;
  return title + (reference.zh ? '' : '（英文）');
}
