import type {Lang} from './i18n';

const messages:Record<string,[string,string,string]>={
  signIn:['Кіру','Войти','Sign in'], register:['Тіркелу','Регистрация','Register'],
  intro:['Жеке кабинет және өз шаруашылығыңыздың деректері.','Личный кабинет и данные вашего хозяйства.','Your account and your farm data.'],
  name:['Аты-жөні','Имя и фамилия','Full name'], email:['Email','Email','Email'],
  password:['Құпиясөз','Пароль','Password'], confirm:['Құпиясөзді қайталаңыз','Повторите пароль','Confirm password'],
  show:['Құпиясөзді көрсету','Показать пароль','Show password'], hide:['Құпиясөзді жасыру','Скрыть пароль','Hide password'],
  passwordHelp:['Кемінде 12 таңба: әріптер мен сандар.','Не менее 12 символов: буквы и цифры.','At least 12 characters, including letters and numbers.'],
  create:['Аккаунт ашу','Создать аккаунт','Create account'], loading:['Күте тұрыңыз…','Подождите…','Please wait…'],
  openHint:['Тіркелгеннен кейін бірден кіресіз. Email әзірге расталмайды; командаға қосылу және пошта арқылы қалпына келтіру қолжетімсіз. Құпиясөзді сақтап қойыңыз.','После регистрации вы сразу войдёте. Почта пока не подтверждается; присоединение к команде и восстановление по почте недоступны. Сохраните пароль.','Sign in immediately after registration. Email is not verified yet; joining a team and email recovery are unavailable. Save your password.'],
  emailHint:['Email мекенжайыңызға растау сілтемесін жібереміз.','Отправим на вашу почту ссылку подтверждения.','We will email you a verification link.'],
  sent:['Растау хаты жіберілді. Сілтемені ашып, содан кейін кіріңіз.','Письмо подтверждения отправлено. Откройте ссылку из письма, затем войдите.','Verification email sent. Open its link, then sign in.'],
  unavailable:['Тіркелу уақытша қолжетімсіз.','Регистрация временно недоступна.','Registration is temporarily unavailable.'],
  invalid:['Email немесе құпиясөз қате.','Неправильная почта или пароль.','Incorrect email or password.'],
  verify:['Алдымен email мекенжайын растаңыз.','Сначала подтвердите почту по ссылке из письма.','Verify your email using the link we sent first.'],
  duplicate:['Бұл email тіркелген. Кіру қойындысын қолданыңыз.','Эта почта уже зарегистрирована. Перейдите во вкладку «Войти».','This email is already registered. Use the Sign in tab.'],
  mismatch:['Құпиясөздер сәйкес келмейді.','Пароли не совпадают.','Passwords do not match.'],
  validation:['Деректерді тексеріңіз: аты-жөні, email және құпиясөз талаптары.','Проверьте имя, почту и требования к паролю.','Check your name, email and password requirements.'],
  retry:['Сұраулар тым көп. Біраз уақыттан кейін қайталаңыз.','Слишком много попыток. Подождите и попробуйте снова.','Too many attempts. Wait and try again.'],
  network:['Сервермен байланыс үзілді. Қайта көріңіз.','Не удалось связаться с сервером. Попробуйте ещё раз.','Could not reach the server. Please try again.'],
  localOnly:['Демо-аккаунттар тек жергілікті нұсқада жұмыс істейді. Бұл сайтта өз аккаунтыңызды тіркеңіз немесе әкімші берген деректермен кіріңіз.','Демо-аккаунты работают только в локальной версии. На этом сайте создайте свой аккаунт или войдите с данными, выданными администратором.','Demo accounts work only in the local version. Create your own account here or use credentials supplied by your administrator.'],
  demoAnalyst:['Аналитик демосы','Демо аналитика','Analyst demo'], demoAdmin:['Әкімші демосы','Демо администратора','Administrator demo'],
  unverified:['Email расталмаған. Жеке кабинет жұмыс істейді; командаға email арқылы қосылу растауды талап етеді.','Почта не подтверждена. Личный кабинет доступен; для добавления в команду по почте требуется её подтверждение.','Email is not verified. Your personal workspace is available; joining a team by email requires verification.'],
};
export function authT(lang:Lang){return (key:string)=>messages[key]?.[{kk:0,ru:1,en:2}[lang]]||key}

export function authErrorKey(status:number,mode:'login'|'register'){
  if(status===401)return 'invalid';
  if(status===403&&mode==='login')return 'verify';
  if(status===409)return 'duplicate';
  if(status===422)return 'validation';
  if(status===429)return 'retry';
  if(status===503&&mode==='register')return 'unavailable';
  return 'network';
}

export function isLocalDemoEmail(email:string){return email.trim().toLowerCase().endsWith('@agro.example')}
