// PlayFabBypass.cs — Bypass PlayFab LoginWithSteam for Raft
// Tries LoginWithCustomID first (may work with modified PlayFab.dll)
// Falls back to faking login state if CustomID not authorized
using System;
using System.Reflection;
using System.Threading;

namespace OnlineFix
{
    public class Main
    {
        private static int s_patched = 0;
        private static Timer s_timer;
        private static string s_customId;

        static Main()
        {
            try
            {
                s_customId = GetMachineId();
                Log("PlayFabBypass loaded, CustomID: " + s_customId);
                s_timer = new Timer(TryPatch, null, 500, 500);
            }
            catch (Exception ex) { Log(".cctor error: " + ex.Message); }
        }

        private static string GetMachineId()
        {
            try
            {
                string raw = Environment.MachineName + "_" + Environment.UserName;
                long hash = 0;
                for (int i = 0; i < raw.Length; i++)
                    hash = hash * 31 + raw[i];
                if (hash < 0) hash = -hash;
                return hash.ToString("X16");
            }
            catch { return "00000000DEADBEEF"; }
        }

        private static void TryPatch(object state)
        {
            try
            {
                Type clientApi = FindType("PlayFab.PlayFabClientAPI");
                Type managerType = FindType("PlayFabManager");
                if (clientApi == null || managerType == null) return;
                if (Interlocked.CompareExchange(ref s_patched, 1, 0) != 0) return;
                s_timer.Change(Timeout.Infinite, Timeout.Infinite);

                // Log TitleId
                Type settingsType = FindType("PlayFab.PlayFabSettings");
                if (settingsType != null)
                {
                    var tidProp = settingsType.GetProperty("TitleId", BindingFlags.Public | BindingFlags.Static);
                    if (tidProp != null)
                        Log("TitleId: " + (tidProp.GetValue(null, null) ?? "null"));
                }

                // Try LoginWithCustomID
                Type reqType = FindType("PlayFab.ClientModels.LoginWithCustomIDRequest");
                if (reqType == null) { Log("LoginWithCustomIDRequest not found"); return; }

                object request = Activator.CreateInstance(reqType);
                SetFieldOrProp(request, "CustomId", s_customId);
                SetFieldOrProp(request, "CreateAccount", true);

                MethodInfo loginMethod = null;
                foreach (var m in clientApi.GetMethods(BindingFlags.Public | BindingFlags.Static))
                    if (m.Name == "LoginWithCustomID") { loginMethod = m; break; }

                if (loginMethod == null) { Log("LoginWithCustomID not found"); return; }

                var pars = loginMethod.GetParameters();
                object[] args = new object[pars.Length];
                args[0] = request;

                // Success callback
                if (pars.Length > 1 && pars[1].ParameterType.IsGenericType)
                {
                    Type rt = pars[1].ParameterType.GetGenericArguments()[0];
                    MethodInfo h = typeof(Main).GetMethod("OnSuccess", BindingFlags.NonPublic | BindingFlags.Static);
                    if (h != null) args[1] = Delegate.CreateDelegate(typeof(Action<>).MakeGenericType(rt), h);
                }
                // Error callback
                if (pars.Length > 2 && pars[2].ParameterType.IsGenericType)
                {
                    Type et = pars[2].ParameterType.GetGenericArguments()[0];
                    MethodInfo h = typeof(Main).GetMethod("OnFailure", BindingFlags.NonPublic | BindingFlags.Static);
                    if (h != null) args[2] = Delegate.CreateDelegate(typeof(Action<>).MakeGenericType(et), h);
                }
                for (int i = 3; i < args.Length; i++) args[i] = null;

                Log("Calling LoginWithCustomID...");
                loginMethod.Invoke(null, args);
                Log("Request sent");
            }
            catch (Exception ex)
            {
                Log("TryPatch error: " + ex.Message);
                Interlocked.Exchange(ref s_patched, 0);
            }
        }

        private static void OnSuccess(object result)
        {
            Log("=== LoginWithCustomID SUCCESS! ===");
            try
            {
                var pfIdProp = result.GetType().GetProperty("PlayFabId");
                if (pfIdProp != null)
                {
                    string pfId = pfIdProp.GetValue(result, null) as string;
                    Log("PlayFabId: " + (pfId != null ? pfId : "null"));
                }

                Type managerType = FindType("PlayFabManager");
                if (managerType == null) return;
                object manager = FindManager(managerType);
                if (manager == null) { Log("No manager instance"); return; }

                MethodInfo m = managerType.GetMethod("OnSteamLoginSuccess",
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
                if (m != null)
                {
                    m.Invoke(manager, new object[] { result });
                    Log("Called OnSteamLoginSuccess with real result!");
                }
            }
            catch (Exception ex) { Log("OnSuccess error: " + ex.ToString()); }
        }

        private static void OnFailure(object error)
        {
            string msg = "";
            try
            {
                var p = error.GetType().GetProperty("ErrorMessage");
                if (p != null) msg = (p.GetValue(error, null) as string) ?? "";
            }
            catch { }
            Log("LoginWithCustomID FAILED: " + msg);

            // Try other login methods
            TryOtherLogins();
        }

        private static void TryOtherLogins()
        {
            try
            {
                Type clientApi = FindType("PlayFab.PlayFabClientAPI");
                if (clientApi == null) return;

                // Try LoginWithAndroidDeviceID (sometimes enabled)
                Type reqType = FindType("PlayFab.ClientModels.LoginWithAndroidDeviceIDRequest");
                if (reqType != null)
                {
                    Log("Trying LoginWithAndroidDeviceID...");
                    object request = Activator.CreateInstance(reqType);
                    SetFieldOrProp(request, "AndroidDeviceId", s_customId);
                    SetFieldOrProp(request, "CreateAccount", true);
                    SetFieldOrProp(request, "AndroidDevice", "OnlineFix");
                    SetFieldOrProp(request, "OS", "Windows");

                    MethodInfo loginMethod = null;
                    foreach (var m in clientApi.GetMethods(BindingFlags.Public | BindingFlags.Static))
                        if (m.Name == "LoginWithAndroidDeviceID") { loginMethod = m; break; }

                    if (loginMethod != null)
                    {
                        var pars = loginMethod.GetParameters();
                        object[] args = new object[pars.Length];
                        args[0] = request;
                        if (pars.Length > 1 && pars[1].ParameterType.IsGenericType)
                        {
                            Type rt = pars[1].ParameterType.GetGenericArguments()[0];
                            MethodInfo h = typeof(Main).GetMethod("OnSuccess", BindingFlags.NonPublic | BindingFlags.Static);
                            if (h != null) args[1] = Delegate.CreateDelegate(typeof(Action<>).MakeGenericType(rt), h);
                        }
                        if (pars.Length > 2 && pars[2].ParameterType.IsGenericType)
                        {
                            Type et = pars[2].ParameterType.GetGenericArguments()[0];
                            MethodInfo h = typeof(Main).GetMethod("OnOtherLoginFailure", BindingFlags.NonPublic | BindingFlags.Static);
                            if (h != null) args[2] = Delegate.CreateDelegate(typeof(Action<>).MakeGenericType(et), h);
                        }
                        for (int i = 3; i < args.Length; i++) args[i] = null;
                        loginMethod.Invoke(null, args);
                        Log("AndroidDeviceID request sent");
                        return;
                    }
                }

                // If all fail, try fake login
                Log("All login methods failed, trying fake login...");
                DoFakeLogin();
            }
            catch (Exception ex) { Log("TryOtherLogins error: " + ex.Message); }
        }

        private static void OnOtherLoginFailure(object error)
        {
            string msg = "";
            try
            {
                var p = error.GetType().GetProperty("ErrorMessage");
                if (p != null) msg = (p.GetValue(error, null) as string) ?? "";
            }
            catch { }
            Log("Other login also FAILED: " + msg);
            DoFakeLogin();
        }

        private static void DoFakeLogin()
        {
            try
            {
                Type managerType = FindType("PlayFabManager");
                if (managerType == null) return;
                object manager = FindManager(managerType);
                if (manager == null) return;

                SetField(manager, managerType, "m_failedToLogin", false);
                SetField(manager, managerType, "m_waitingForTicketResponse", false);

                FieldInfo signedIn = managerType.GetField("SignedIntoPlayfab",
                    BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static);
                if (signedIn != null)
                {
                    signedIn.SetValue(signedIn.IsStatic ? null : manager, true);
                    Log("Set SignedIntoPlayfab = true");
                }
                Log("Fake login applied — online features may be limited");
            }
            catch (Exception ex) { Log("DoFakeLogin error: " + ex.Message); }
        }

        // Helpers
        private static Type FindType(string name)
        {
            foreach (var asm in AppDomain.CurrentDomain.GetAssemblies())
            {
                Type t = asm.GetType(name);
                if (t != null) return t;
            }
            return null;
        }

        private static object FindManager(Type managerType)
        {
            try
            {
                Type objType = FindType("UnityEngine.Object");
                if (objType == null) return null;
                foreach (var m in objType.GetMethods(BindingFlags.Public | BindingFlags.Static))
                {
                    if (m.Name == "FindObjectOfType" && !m.IsGenericMethod)
                    {
                        var pars = m.GetParameters();
                        if (pars.Length == 1 && pars[0].ParameterType == typeof(Type))
                            return m.Invoke(null, new object[] { managerType });
                    }
                }
            }
            catch { }
            return null;
        }

        private static void SetFieldOrProp(object obj, string name, object value)
        {
            Type t = obj.GetType();
            FieldInfo f = t.GetField(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
            if (f != null) { f.SetValue(obj, value); return; }
            PropertyInfo p = t.GetProperty(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
            if (p != null && p.CanWrite) p.SetValue(obj, value, null);
        }

        private static void SetField(object obj, Type t, string name, object value)
        {
            FieldInfo f = t.GetField(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
            if (f != null) f.SetValue(obj, value);
        }

        private static void Log(string msg)
        {
            try
            {
                string path = System.IO.Path.Combine(
                    System.IO.Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location) ?? ".",
                    "playfab_bypass.log");
                System.IO.File.AppendAllText(path,
                    DateTime.Now.ToString("HH:mm:ss.fff") + " " + msg + "\r\n");
            }
            catch { }
        }
    }
}
