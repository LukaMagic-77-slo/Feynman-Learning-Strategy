import {expect, test} from '@playwright/test';

test('邀请账号登录、刷新恢复练习和退出', async ({page}) => {
  const account = {id:'alice-id', username:'alice'};
  let signedIn = false;
  await page.route('**/api/session', route => signedIn
    ? route.fulfill({json:account})
    : route.fulfill({status:401, json:{detail:'请先登录'}}));
  await page.route('**/api/login', route => {
    if (route.request().postDataJSON().password !== 'fixture-password') {
      return route.fulfill({status:401, json:{detail:'账号或密码错误'}});
    }
    signedIn = true;
    return route.fulfill({json:account});
  });
  await page.route('**/api/logout', route => {
    signedIn = false;
    return route.fulfill({json:{signed_out:true}});
  });
  await page.route('**/api/health', route => route.fulfill({json:{database:true}}));
  await page.route('**/api/chats', route => route.fulfill({json:[]}));
  await page.route('**/api/sections', route => route.fulfill({json:['随机事件与概率']}));
  await page.route('**/api/topics?*', route => route.fulfill({json:['全概率与贝叶斯公式']}));
  await page.route('**/api/practice/current', route => route.fulfill({json:{
    question:{
      exercise_id:'active-practice', question:'怎样用贝叶斯公式更新概率？',
      section:'随机事件与概率', topic:'全概率与贝叶斯公式',
    },
    result:null,
  }}));
  await page.setViewportSize({width:390,height:844});
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'登录费曼'})).toBeVisible();
  await expect(page.getByRole('button',{name:'登录',exact:true})).toHaveCSS('background-color','rgb(54, 86, 212)');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({path:'test-results/login-mobile.png',fullPage:true,animations:'disabled'});
  await page.getByLabel('账号').fill('alice');
  await page.getByLabel('密码').fill('wrong-password');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await expect(page.getByRole('alert')).toHaveText('账号或密码错误');
  await page.getByLabel('密码').fill('fixture-password');
  await page.getByRole('button',{name:'登录',exact:true}).click();
  await page.getByRole('button',{name:'费曼练习'}).click();
  await expect(page.getByText('怎样用贝叶斯公式更新概率？')).toBeVisible();
  await page.reload();
  await page.getByRole('button',{name:'费曼练习'}).click();
  await expect(page.getByText('怎样用贝叶斯公式更新概率？')).toBeVisible();
  await expect(page.getByRole('combobox',{name:'选择主题'})).toHaveValue('全概率与贝叶斯公式');
  await page.getByRole('button',{name:'退出登录'}).click();
  await expect(page.getByRole('heading',{name:'登录费曼'})).toBeVisible();
});
