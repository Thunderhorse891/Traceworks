// Keep Python's portable build in sync with the JS research library.
// Export only review links. Do not package templates that send case details.
import {readFileSync, writeFileSync} from 'node:fs';
import {PACKAGES} from '../netlify/functions/_lib/packages.js';
import {openWebKeywordsForPackage, publicRecordFamiliesForPackage} from '../netlify/functions/_lib/package-contract.js';
import {SOURCE_STATUS, CONFIDENCE} from '../netlify/functions/_lib/workflow-results.js';
const config = JSON.parse(readFileSync('netlify/functions/_lib/sources/texas-first.json'));
const topics = Object.entries(PACKAGES).map(([id,p]) => ({
  id, name: p.name, sections: p.sections,
  keywords: openWebKeywordsForPackage(id), families: publicRecordFamiliesForPackage(id)
}));
const portals = Object.entries(config).flatMap(([family,list]) =>
  list.filter(row => row.portal).map(({name,portal,coverage}) => {
    if (new URL(portal).protocol !== 'https:' || /[{}]/.test(portal)) throw Error('Invalid portal');
    return {name, url:portal, family, counties:coverage?.counties || []};
  }));
const data = JSON.stringify({topics, portals, status:SOURCE_STATUS, confidence:CONFIDENCE},null,2) + '\n';
const path = 'desktop/app/traceworks.json';
if (process.argv.includes('--check')) {
  if (readFileSync(path,'utf8').replaceAll('\r\n','\n')!==data) throw Error('Run npm run catalog to refresh the desktop catalog.');
} else writeFileSync(path,data);
