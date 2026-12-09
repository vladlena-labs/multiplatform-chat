import copy, json, tempfile, unittest, sys, urllib.parse
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import Translator as t

class FreeProviders(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.config=Path(self.tmp.name)
        self.patch=patch.object(t,'CONFIG',self.config);self.patch.start()
        self.e=t.Engine();self.e.settings['enabled']=True;self.e.paced=lambda f,*args:f(*args)
        self.calls=[]
    def tearDown(self):
        self.e.pool.shutdown();self.patch.stop();self.tmp.cleanup()
    def mem(self,url,headers,body):
        self.calls.append((url,headers,body));params=urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertTrue(url.startswith('https://api.mymemory.translated.net/get?'))
        self.assertLessEqual(len(params['q'][0].encode()),500)
        return {'responseStatus':200,'responseData':{'translatedText':'Перевод'}}
    def translate(self,text,**kw):return self.e.submit(dict(text=text,**kw))
    def test_default_and_no_key(self):
        self.assertEqual(self.e.settings['provider'],'mymemory')
        with patch.object(t,'wire',self.mem),patch.object(t,'secret',side_effect=AssertionError('No key!')):
            for msg,src in [('Hello stream','en'),('今日も配信ありがとう！','ja'),('谢谢直播','zh-CN'),('謝謝直播','zh-TW'),('오늘 방송도 고마워요!','ko')]:
                self.assertEqual(self.translate(msg)['provider'],'mymemory')
                self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.calls[-1][0]).query)['langpair'][0],src+'|ru')
            self.assertTrue(self.translate('Привет!')['same']);self.assertEqual(len(self.calls),5)
    def test_email_and_quota_cache(self):
        self.e.settings['email']='test@example.com'
        with patch.object(t,'wire',self.mem):
            self.translate('Hello');self.translate('Hello')
        self.assertEqual(len(self.calls),1);self.assertEqual(self.e.memory_usage()[0],5)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.calls[0][0]).query)['de'],['test@example.com'])
        self.e.reserve_memory(49995,True)
        with patch.object(t,'wire',self.mem),self.assertRaisesRegex(ValueError,'лимит'):
            self.translate('goodbye')
        self.assertEqual(len(self.calls),1)
    def test_utf8_split(self):
        self.e.settings['source']='ja'
        with patch.object(t,'wire',self.mem):self.translate('あ'*400)
        self.assertEqual(len(self.calls),3);self.assertEqual(self.e.memory_usage()[0],400)
    def test_service_quota_no_fallback(self):
        with patch.object(t,'wire',return_value={'responseStatus':403,'responseDetails':'Quota exceeded'}) as mock:
            for i in range(2):
                with self.assertRaisesRegex(ValueError,'Лимит'):self.translate('hello')
            self.assertEqual(mock.call_count,1)
    def test_reply_and_target(self):
        with patch.object(t,'wire',self.mem):self.translate('Привет',action='reply',target='zh-Hant')
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlsplit(self.calls[0][0]).query)['langpair'],['ru|zh-TW'])
    def test_deepl(self):
        self.e.settings['provider']='deepl';self.e.keys['deepl']='fixture'
        with patch.object(t,'wire',return_value={'translations':[{'text':'Спасибо','detected_source_language':'JA'}]}) as mock:
            self.assertEqual(self.translate('ありがとう')['text'],'Спасибо')
            url,headers,body=mock.call_args.args
            self.assertEqual(url,'https://api.deepl.com/v2/translate');self.assertEqual(headers['Authorization'],'DeepL-Auth-Key fixture');self.assertEqual(body['target_lang'],'RU');self.assertNotIn('source_lang',body)
        with patch.object(t,'wire',return_value={'character_count':42,'character_limit':1000000}) as mock:
            self.assertEqual(self.e.provider('deepl',self.e.settings).usage()['character_count'],42)
            self.assertTrue(mock.call_args.args[0].endswith('/usage'))
    def test_libre(self):
        self.e.settings['provider']='libre';self.e.keys['libre']=''
        with patch.object(t,'wire',return_value={'translatedText':['Привет'],'detectedLanguage':{'language':'en'}}) as mock:
            self.assertEqual(self.translate('Hello')['provider'],'libre')
            url,headers,body=mock.call_args.args
            self.assertEqual(url,'http://127.0.0.1:5000/translate');self.assertNotIn('api_key',body);self.assertEqual(body['source'],'auto')
    def test_config_preserves_existing_provider(self):
        self.e.configure(dict(t.DEFAULT,provider='google'))
        self.assertEqual(t.load()['provider'],'google')
        self.e.configure(dict(t.DEFAULT,provider='mymemory',email='test@example.com'))
        self.assertEqual(t.load()['email'],'test@example.com')
        with self.assertRaises(ValueError):t.validate(dict(t.DEFAULT,provider='libre',libreUrl='http://unsafe.example.com'))
if __name__=='__main__':unittest.main()
