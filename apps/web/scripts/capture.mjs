import { chromium } from '@playwright/test';
const browser=await chromium.launch();
for(const [name,width,height] of [['desktop',1440,900],['tablet',820,1180],['phone',390,844]]){
 for(const theme of ['dark','light']){
  const page=await browser.newPage({viewport:{width,height},colorScheme:theme});
  await page.goto('http://127.0.0.1:8081/library');
  await page.getByRole('heading',{name:/library|show list/i}).first().waitFor();
  await page.screenshot({path:`/tmp/medusa-react-evidence/after-${theme}-${name}.png`,fullPage:true});await page.close();
 }
}
await browser.close();
