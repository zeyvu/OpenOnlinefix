using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text;
using <PrivateImplementationDetails>{3E491812-9D4D-4F4D-BAF7-5CDE26D5E9E1};
using HarmonyLib;
using PlayFab;
using PlayFab.ClientModels;
using Steamworks;
using 웈;

[assembly: CompilationRelaxations(8)]
[assembly: RuntimeCompatibility(WrapNonExceptionThrows = true)]
[assembly: Debuggable(DebuggableAttribute.DebuggingModes.IgnoreSymbolStoreSequencePoints)]
[assembly: AssemblyTitle("Patcher for Valheim")]
[assembly: AssemblyDescription("")]
[assembly: AssemblyConfiguration("")]
[assembly: AssemblyCompany("Online-Fix.Me")]
[assembly: AssemblyProduct("")]
[assembly: AssemblyCopyright("Copyright © 2025, 0xdeadc0de")]
[assembly: AssemblyTrademark("")]
[assembly: ComVisible(false)]
[assembly: Guid("d8354e52-67a3-493f-b6bb-9f330c924b80")]
[assembly: AssemblyFileVersion("1.0.0.0")]
[assembly: TargetFramework(".NETFramework,Version=v4.7.2", FrameworkDisplayName = ".NET Framework 4.7.2")]
[assembly: AssemblyVersion("1.0.0.0")]
namespace OnlineFix
{
	public class Main
	{
		[DllImport("user32.dll", CharSet = CharSet.Auto, EntryPoint = "MessageBox", SetLastError = true)]
		private static extern int 웈(IntPtr P_0, string P_1, string P_2, uint P_3);

		public static void Init()
		{
			string location = Assembly.GetExecutingAssembly().Location;
			if (!File.Exists(location.Substring(0, location.LastIndexOf(62348642-BBB1-4DA0-AA3A-02EC8F689924.웈()) + 1) + 62348642-BBB1-4DA0-AA3A-02EC8F689924.웉()))
			{
				string name = 62348642-BBB1-4DA0-AA3A-02EC8F689924.웎();
				using (Stream stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
				{
					byte[] array = new byte[stream.Length];
					stream.Read(array, 0, array.Length);
					Assembly.Load(array);
				}
				웈();
			}
		}

		public static void InitWithBeepInEx()
		{
			웈();
		}

		private static void 웈()
		{
			//IL_0044: Unknown result type (might be due to invalid IL or missing references)
			//IL_0060: Unknown result type (might be due to invalid IL or missing references)
			//IL_006d: Expected Obj, but got Unknown
			try
			{
				MethodInfo method = typeof(PlayFabClientAPI).GetMethod(62348642-BBB1-4DA0-AA3A-02EC8F689924.웋());
				if (method == null)
				{
					웈(IntPtr.Zero, 62348642-BBB1-4DA0-AA3A-02EC8F689924.웕(), 62348642-BBB1-4DA0-AA3A-02EC8F689924.욜(), 16u);
					Environment.Exit(4919);
				}
				new Harmony(62348642-BBB1-4DA0-AA3A-02EC8F689924.외()).Patch((MethodBase)method, new HarmonyMethod(typeof(global::웈.웈).GetMethod(62348642-BBB1-4DA0-AA3A-02EC8F689924.웏(), BindingFlags.Static | BindingFlags.NonPublic)), (HarmonyMethod)null, (HarmonyMethod)null, (HarmonyMethod)null);
			}
			catch (Exception ex)
			{
				웈(IntPtr.Zero, 62348642-BBB1-4DA0-AA3A-02EC8F689924.욾() + ex.Message, 62348642-BBB1-4DA0-AA3A-02EC8F689924.욜(), 16u);
				Environment.Exit(4919);
			}
		}
	}
}
namespace 웈
{
	internal class 웈
	{
		private static bool Prefix(Action<LoginResult> resultCallback, Action<PlayFabError> errorCallback)
		{
			//IL_0000: Unknown result type (might be due to invalid IL or missing references)
			//IL_0005: Unknown result type (might be due to invalid IL or missing references)
			//IL_0011: Unknown result type (might be due to invalid IL or missing references)
			//IL_0012: Unknown result type (might be due to invalid IL or missing references)
			//IL_0017: Unknown result type (might be due to invalid IL or missing references)
			//IL_0033: Expected Obj, but got Unknown
			PlayFabClientAPI.LoginWithCustomID(new LoginWithCustomIDRequest
			{
				CreateAccount = true,
				CustomId = ((object)SteamUser.GetSteamID()/*cast due to constrained. prefix*/).ToString()
			}, resultCallback, errorCallback, (object)null, (Dictionary<string, string>)null);
			return false;
		}
	}
}
namespace <PrivateImplementationDetails>{3E491812-9D4D-4F4D-BAF7-5CDE26D5E9E1}
{
	[StructLayout(LayoutKind.Auto, CharSet = CharSet.Auto)]
	internal class 62348642-BBB1-4DA0-AA3A-02EC8F689924
	{
		[StructLayout(LayoutKind.Explicit, Pack = 1, Size = 157)]
		private struct 2
		{
		}

		internal static 2 3/* Not supported: data(F6 DC C1 C7 C6 DB D8 DD 8C C7 CC CD E9 C9 C8 CC D4 DE FE D0 C6 91 D0 D4 D0 9D 80 F9 D7 C5 D9 DA E4 F2 A6 ED E2 E3 C0 E2 E5 EA EE D6 EF F3 EC D6 EE FE F9 F4 DD F0 E9 F1 F6 B3 FE FE E2 B7 F2 FC 84 8F C8 99 82 8E 8F 88 C2 97 8F C1 96 86 90 86 92 DA D8 AB 9B 8F 93 8F 86 D3 84 99 97 83 D4 81 A5 EB A7 A7 A2 A6 A2 A8 EF A5 A9 B9 E8 AA A1 EB 9F A9 AA B6 AC AA BD F3 BD BD BC B8 B8 B2 B2 BC 52 7B 5A 4C 48 46 54 7E 4D 4E 45 55 4E 4E 4A 42 1A 4C 5D 57 4A 1F 4B 4F 5D 5D 57 10 3C) */;

		internal static byte[] 4 = new byte[157]
		{
			246, 220, 193, 199, 198, 219, 216, 221, 140, 199,
			204, 205, 233, 201, 200, 204, 212, 222, 254, 208,
			198, 145, 208, 212, 208, 157, 128, 249, 215, 197,
			217, 218, 228, 242, 166, 237, 226, 227, 192, 226,
			229, 234, 238, 214, 239, 243, 236, 214, 238, 254,
			249, 244, 221, 240, 233, 241, 246, 179, 254, 254,
			226, 183, 242, 252, 132, 143, 200, 153, 130, 142,
			143, 136, 194, 151, 143, 193, 150, 134, 144, 134,
			146, 218, 216, 171, 155, 143, 147, 143, 134, 211,
			132, 153, 151, 131, 212, 129, 165, 235, 167, 167,
			162, 166, 162, 168, 239, 165, 169, 185, 232, 170,
			161, 235, 159, 169, 170, 182, 172, 170, 189, 243,
			189, 189, 188, 184, 184, 178, 178, 188, 82, 123,
			90, 76, 72, 70, 84, 126, 77, 78, 69, 85,
			78, 78, 74, 66, 26, 76, 93, 87, 74, 31,
			75, 79, 93, 93, 87, 16, 60
		};

		internal static string[] 5 = new string[9];

		private static string 6(int P_0, int P_1, int P_2)
		{
			string text = Encoding.UTF8.GetString(4, P_1, P_2);
			5[P_0] = text;
			return text;
		}

		public static string 웈()
		{
			return 5[0] ?? 6(0, 0, 1);
		}

		public static string 웉()
		{
			return 5[1] ?? 6(1, 1, 11);
		}

		public static string 웎()
		{
			return 5[2] ?? 6(2, 12, 26);
		}

		public static string 웋()
		{
			return 5[3] ?? 6(3, 38, 14);
		}

		public static string 웕()
		{
			return 5[4] ?? 6(4, 52, 60);
		}

		public static string 욜()
		{
			return 5[5] ?? 6(5, 112, 5);
		}

		public static string 외()
		{
			return 5[6] ?? 6(6, 117, 12);
		}

		public static string 웏()
		{
			return 5[7] ?? 6(7, 129, 6);
		}

		public static string 욾()
		{
			return 5[8] ?? 6(8, 135, 22);
		}

		static 62348642-BBB1-4DA0-AA3A-02EC8F689924()
		{
			for (int i = 0; i < 4.Length; i++)
			{
				4[i] = (byte)(4[i] ^ i ^ 0xAA);
			}
		}
	}
}
