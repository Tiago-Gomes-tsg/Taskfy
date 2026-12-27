// O acesso completo da Tela remota: mostra e usa os pedidos de administrador, as janelas de administrador e a tela de
// bloqueio. O Windows só deixa isso a um serviço, que a pessoa liga aqui, com a autorização de administrador.
//
// Ele não confia no Taskfy nem em outro programa deste computador. Cada clique e cada tecla vêm assinados pelo aparelho
// que a pessoa escolheu, e a chave que assina nunca passa por aqui. Quem está neste computador sem ser administrador
// não consegue usar este serviço para ganhar mais poder. Veja docs/acesso-completo.md.
//
// Compilado com o csc.exe que já vem no Windows, por isso a linguagem é o C# 5.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Pipes;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.ServiceProcess;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Taskfy: acesso completo da Tela remota")]
[assembly: AssemblyProduct("Taskfy")]
[assembly: AssemblyVersion("1.0.0.0")]

static class Programa
{
    internal const string Versao = "1";
    internal const string Servico = "TaskfyAcesso";

    // Sem [STAThread]: ele cria uma janela escondida, e uma thread com janela não muda de área de trabalho.
    static int Main(string[] args)
    {
        try
        {
            string what = args.Length > 0 ? args[0] : "";
            if (what == "--servico") { ServiceBase.Run(new Vigia()); return 0; }
            if (what == "--sessao" && args.Length == 2) return Sessao.Rodar(int.Parse(args[1], CultureInfo.InvariantCulture));
            if (what == "--ligar" && args.Length == 5) return Instalar.Ligar(args[1], args[2], args[3], args[4]);
            if (what == "--desligar") return Instalar.Desligar();
#if PROVA
            if (what == "--aviso" && args.Length == 2) return Aviso.Fotografar(args[1]);
            if (what == "--numero" && args.Length == 2) { Console.WriteLine(Instalar.Numero(Guardado.LerChave(args[1]))); return 0; }
#endif
            return 1;
        }
        catch (Exception error)
        {
            if (args.Length > 0 && (args[0] == "--ligar" || args[0] == "--desligar"))
                MessageBox.Show("Não deu certo: " + error.Message, "Taskfy", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}

/// Quem pode, guardado onde só um administrador escreve.
static class Guardado
{
#if PROVA
    const string Lugar = @"SOFTWARE\TaskfyProva\Acesso";
    static RegistryKey Raiz() { return RegistryKey.OpenBaseKey(RegistryHive.CurrentUser, RegistryView.Registry64); }
#else
    const string Lugar = @"SOFTWARE\Taskfy\Acesso";
    static RegistryKey Raiz() { return RegistryKey.OpenBaseKey(RegistryHive.LocalMachine, RegistryView.Registry64); }
#endif

    internal static bool IdValido(string id) { return id != null && Regex.IsMatch(id, @"\A[0-9a-f]{32}\z"); }

    internal static byte[] Chave(string id)
    {
        if (!IdValido(id)) return null;
        using (RegistryKey root = Raiz())
        using (RegistryKey key = root.OpenSubKey(Lugar + @"\Aparelhos\" + id))
        {
            string text = key == null ? null : key.GetValue("Chave") as string;
            return text == null ? null : LerChave(text);
        }
    }

    /// Os dois números do ponto na curva P-256, com 32 bytes cada um.
    internal static byte[] LerChave(string text)
    {
        byte[] point = Convert.FromBase64String(text);
        if (point.Length != 64) throw new FormatException("A chave do aparelho não é válida.");
        return point;
    }

    internal static string Usuario()
    {
        using (RegistryKey root = Raiz())
        using (RegistryKey key = root.OpenSubKey(Lugar)) return key == null ? null : key.GetValue("Usuario") as string;
    }

    internal static void Guardar(string id, string name, string point, string user)
    {
        using (RegistryKey root = Raiz())
        {
            using (RegistryKey key = root.CreateSubKey(Lugar))
            {
                string before = key.GetValue("Usuario") as string;
                // Outra pessoa deste computador começa sem os aparelhos da anterior.
                if (before != null && before != user) key.DeleteSubKeyTree("Aparelhos", false);
                key.SetValue("Usuario", user);
                key.SetValue("Versao", Programa.Versao);
            }
            using (RegistryKey key = root.CreateSubKey(Lugar + @"\Aparelhos\" + id))
            {
                key.SetValue("Nome", name);
                key.SetValue("Chave", point);
            }
        }
    }

    internal static void Esquecer(string id)
    {
        if (!IdValido(id)) return;
        using (RegistryKey root = Raiz()) root.DeleteSubKeyTree(Lugar + @"\Aparelhos\" + id, false);
    }

    internal static void EsquecerTudo()
    {
        using (RegistryKey root = Raiz()) root.DeleteSubKeyTree(Lugar, false);
    }
}

/// O que o aparelho mandou é mesmo dele, é de agora e nunca foi feito antes.
sealed class Conferencia
{
    string desafio = Novo();
    DateTime parado = DateTime.MinValue;
    readonly Dictionary<string, long> feitos = new Dictionary<string, long>();

    static string Novo()
    {
        byte[] bytes = new byte[32];
        using (RandomNumberGenerator source = RandomNumberGenerator.Create()) source.GetBytes(bytes);
        return Convert.ToBase64String(bytes);
    }

    internal string Desafio { get { lock (feitos) return desafio; } }

    /// O que foi assinado até agora deixa de valer.
    internal void Trocar()
    {
        lock (feitos) { desafio = Novo(); feitos.Clear(); }
    }

    /// Alguém clicou em Encerrar. Por um minuto nada vale, nem com uma assinatura certa.
    internal void Fechar() { lock (feitos) parado = DateTime.UtcNow.AddMinutes(1); }

    internal bool Vale(string device, long count, string text, string sign)
    {
        byte[] point = Guardado.Chave(device);
        if (point == null || text == null || sign == null) return false;
        byte[] signature;
        try { signature = Convert.FromBase64String(sign); } catch (FormatException) { return false; }
        if (signature.Length != 64) return false;
        lock (feitos)
        {
            if (DateTime.UtcNow < parado) return false;
            long last;
            if (feitos.TryGetValue(device, out last) && count <= last) return false;
            string message = "taskfy-acesso-1\n" + desafio + "\n" + count.ToString(CultureInfo.InvariantCulture) + "\n" + text;
            byte[] blob = new byte[72];
            BitConverter.GetBytes(0x31534345).CopyTo(blob, 0);  // ECS1: uma chave pública da curva P-256.
            BitConverter.GetBytes(32).CopyTo(blob, 4);
            point.CopyTo(blob, 8);
            using (CngKey key = CngKey.Import(blob, CngKeyBlobFormat.EccPublicBlob))
            using (ECDsaCng curve = new ECDsaCng(key))
            {
                curve.HashAlgorithm = CngAlgorithm.Sha256;
                if (!curve.VerifyData(Encoding.UTF8.GetBytes(message), signature)) return false;
            }
            feitos[device] = count;
            return true;
        }
    }
}

/// O mouse e o teclado. As regras são as de taskfy/integrations/system/hands.py.
sealed class Maos
{
    sealed class Invalido : Exception { internal Invalido(string text) : base(text) { } }

    const uint Mover = 0x0001, Absoluto = 0x8000, Inteira = 0x4000, Roda = 0x0800, RodaLado = 0x1000;
    const uint Longe = 0x0001, Subir = 0x0002, Letra = 0x0004;
    const int MaisEventos = 200, MaisTexto = 5000, MaisTeclas = 12;

    static readonly Dictionary<string, uint[]> Botoes = new Dictionary<string, uint[]> {
        { "left", new uint[] { 0x0002, 0x0004, 0 } }, { "right", new uint[] { 0x0008, 0x0010, 0 } },
        { "middle", new uint[] { 0x0020, 0x0040, 0 } }, { "back", new uint[] { 0x0080, 0x0100, 1 } },
        { "forward", new uint[] { 0x0080, 0x0100, 2 } },
    };
    static readonly Dictionary<string, ushort> Extras = new Dictionary<string, ushort> {
        { "ctrl", 0x11 }, { "alt", 0x12 }, { "shift", 0x10 }, { "win", 0x5B },
    };
    static readonly Dictionary<string, ushort> Teclas = new Dictionary<string, ushort> {
        { "Enter", 0x0D }, { "Escape", 0x1B }, { "Backspace", 0x08 }, { "Tab", 0x09 }, { "Space", 0x20 }, { "Delete", 0x2E },
        { "Insert", 0x2D }, { "Home", 0x24 }, { "End", 0x23 }, { "PageUp", 0x21 }, { "PageDown", 0x22 }, { "Left", 0x25 },
        { "Up", 0x26 }, { "Right", 0x27 }, { "Down", 0x28 }, { "PrintScreen", 0x2C }, { "Menu", 0x5D }, { "CapsLock", 0x14 },
        { "Win", 0x5B }, { "Pause", 0x13 }, { "ScrollLock", 0x91 }, { "NumLock", 0x90 }, { "Control", 0x11 }, { "Alt", 0x12 },
        { "Shift", 0x10 },
    };
    static readonly HashSet<ushort> Distantes = new HashSet<ushort> {
        0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x5D, 0x5B, 0x90,
    };

    SortedSet<string> apertados = new SortedSet<string>(StringComparer.Ordinal);
    List<ushort> seguras = new List<ushort>();

    static Maos() { for (int i = 1; i <= 12; i++) Teclas["F" + i] = (ushort)(0x6F + i); }

    /// Faz em ordem. Falso quando o Windows não aceitou tudo.
    internal bool Fazer(string text)
    {
        Dictionary<string, object> data = new JavaScriptSerializer().DeserializeObject(text) as Dictionary<string, object>;
        object[] events = data == null ? null : Valor(data, "events") as object[];
        if (events == null || events.Length > MaisEventos) throw new Invalido("Pedido inválido.");
        List<Nativo.Area> screens = Nativo.Monitores();
        if (screens.Count == 0) return false;
        int index = (int)Parte(Valor(data, "screen") ?? 0, 0, 64);
        Nativo.Area monitor = screens[index < screens.Count ? index : 0];
        SortedSet<string> held = new SortedSet<string>(apertados, StringComparer.Ordinal);
        List<ushort> keys = new List<ushort>(seguras);
        List<Nativo.Input> items = new List<Nativo.Input>();
        foreach (object item in events)
        {
            Dictionary<string, object> one = item as Dictionary<string, object>;
            if (one == null) throw new Invalido("Pedido inválido.");
            Ler(one, monitor, held, keys, items);
        }
        bool whole = Nativo.Enviar(items);
        if (!whole)
        {
            // Soltar o que já está solto não faz mal.
            held.UnionWith(apertados);
            foreach (ushort code in seguras) if (!keys.Contains(code)) keys.Add(code);
        }
        apertados = held;
        seguras = keys;
        return whole;
    }

    internal void Soltar()
    {
        List<Nativo.Input> items = new List<Nativo.Input>();
        Solturas(apertados, seguras, items);
        apertados.Clear();
        seguras.Clear();
        Nativo.Enviar(items);
    }

    static void Solturas(SortedSet<string> held, List<ushort> keys, List<Nativo.Input> items)
    {
        foreach (string name in held) items.Add(Nativo.Mouse(Botoes[name][1], 0, 0, (int)Botoes[name][2]));
        for (int i = keys.Count - 1; i >= 0; i--) items.Add(Tecla(keys[i], true));
    }

    static object Valor(Dictionary<string, object> data, string name)
    {
        object found;
        return data.TryGetValue(name, out found) ? found : null;
    }

    static double Parte(object value, double least, double most)
    {
        if (!(value is int || value is long || value is decimal || value is double)) throw new Invalido("Pedido inválido.");
        double number = Convert.ToDouble(value, CultureInfo.InvariantCulture);
        if (double.IsNaN(number) || double.IsInfinity(number)) throw new Invalido("Pedido inválido.");
        return Math.Min(most, Math.Max(least, number));
    }

    static Nativo.Input Tecla(ushort code, bool up)
    {
        uint flags = (Distantes.Contains(code) ? Longe : 0) | (up ? Subir : 0);
        return Nativo.Tecla(code, Nativo.Posicao(code), flags);
    }

    static ushort Codigo(string name)
    {
        ushort code;
        if (Teclas.TryGetValue(name, out code)) return code;
        if (name.Length == 1)
        {
            char letter = name[0];
            if (letter < 128 && char.IsLetterOrDigit(letter)) return char.ToUpperInvariant(letter);
            short found = Nativo.TeclaDaLetra(letter);
            if (found != -1) return (ushort)(found & 0xFF);
        }
        throw new Invalido("Este computador não conhece esta tecla.");
    }

    static void Escrever(string text, List<Nativo.Input> items)
    {
        text = text.Replace("\r\n", "\n").Replace("\r", "\n");
        for (int i = 0; i < text.Length; i++)
        {
            char letter = text[i];
            if (letter == '\n' || letter == '\t')
            {
                ushort code = (ushort)(letter == '\n' ? 0x0D : 0x09);
                items.Add(Tecla(code, false));
                items.Add(Tecla(code, true));
                continue;
            }
            if (char.IsControl(letter)) continue;
            int units = char.IsHighSurrogate(letter) && i + 1 < text.Length ? 2 : 1;
            for (int n = 0; n < units; n++) items.Add(Nativo.Tecla(0, text[i + n], Letra));
            for (int n = 0; n < units; n++) items.Add(Nativo.Tecla(0, text[i + n], Letra | Subir));
            i += units - 1;
        }
    }

    static void Ler(Dictionary<string, object> one, Nativo.Area monitor, SortedSet<string> held, List<ushort> keys, List<Nativo.Input> items)
    {
        string kind = Valor(one, "do") as string ?? "";
        if (kind == "look") return;  // Só avisa que o aparelho continua ali.
        if (kind == "text")
        {
            string text = Valor(one, "text") as string ?? "";
            Escrever(text.Length > MaisTexto ? text.Substring(0, MaisTexto) : text, items);
            return;
        }
        if (kind == "press" || kind == "release")
        {
            ushort code = Codigo(Valor(one, "key") as string ?? "");
            if (kind == "release")
            {
                // Uma que não foi apertada daqui pode ser a mão de quem está no computador.
                if (keys.Remove(code)) items.Add(Tecla(code, true));
                return;
            }
            if (!keys.Contains(code))
            {
                if (keys.Count >= MaisTeclas) throw new Invalido("Pedido inválido.");
                keys.Add(code);
            }
            items.Add(Tecla(code, false));
            return;
        }
        if (kind == "free")
        {
            Solturas(held, keys, items);
            held.Clear();
            keys.Clear();
            return;
        }
        List<ushort> extra = new List<ushort>();
        object[] wanted = Valor(one, "with") as object[];
        if (wanted != null)
            foreach (object name in wanted)
            {
                ushort code;
                if (name is string && Extras.TryGetValue((string)name, out code) && !extra.Contains(code)) extra.Add(code);
            }
        if (kind == "key")
        {
            ushort code = Codigo(Valor(one, "key") as string ?? "");
            foreach (ushort before in extra) items.Add(Tecla(before, false));
            items.Add(Tecla(code, false));
            items.Add(Tecla(code, true));
            for (int i = extra.Count - 1; i >= 0; i--) items.Add(Tecla(extra[i], true));
            return;
        }
        if (kind == "wheel")
        {
            int down = (int)Math.Round(Parte(Valor(one, "y") ?? 0, -20, 20) * 120), side = (int)Math.Round(Parte(Valor(one, "x") ?? 0, -20, 20) * 120);
            foreach (ushort before in extra) items.Add(Tecla(before, false));
            if (down != 0) items.Add(Nativo.Mouse(Roda, 0, 0, -down));
            if (side != 0) items.Add(Nativo.Mouse(RodaLado, 0, 0, side));
            for (int i = extra.Count - 1; i >= 0; i--) items.Add(Tecla(extra[i], true));
            return;
        }
        if (kind != "move" && kind != "click" && kind != "down" && kind != "up")
            throw new Invalido("Este computador não conhece esta ação. Atualize o Taskfy dele.");
        Nativo.Area all = Nativo.Inteira();
        int column = monitor.X + Math.Min(monitor.Largura - 1, (int)(Parte(Valor(one, "x"), 0, 1) * monitor.Largura));
        int line = monitor.Y + Math.Min(monitor.Altura - 1, (int)(Parte(Valor(one, "y"), 0, 1) * monitor.Altura));
        items.Add(Nativo.Mouse(Mover | Absoluto | Inteira,
            (int)Math.Ceiling((column - all.X) * 65536.0 / Math.Max(1, all.Largura)),
            (int)Math.Ceiling((line - all.Y) * 65536.0 / Math.Max(1, all.Altura)), 0));
        if (kind == "move") return;
        string button = Valor(one, "button") as string ?? "left";
        if (!Botoes.ContainsKey(button)) throw new Invalido("Pedido inválido.");
        if (Nativo.Trocados() && (button == "left" || button == "right")) button = button == "left" ? "right" : "left";
        uint[] flags = Botoes[button];
        if (kind == "down") { held.Add(button); items.Add(Nativo.Mouse(flags[0], 0, 0, (int)flags[2])); return; }
        if (kind == "up") { held.Remove(button); items.Add(Nativo.Mouse(flags[1], 0, 0, (int)flags[2])); return; }
        foreach (ushort before in extra) items.Add(Tecla(before, false));
        items.Add(Nativo.Mouse(flags[0], 0, 0, (int)flags[2]));
        items.Add(Nativo.Mouse(flags[1], 0, 0, (int)flags[2]));
        for (int i = extra.Count - 1; i >= 0; i--) items.Add(Tecla(extra[i], true));
    }
}

/// Na sessão da pessoa, atende o Taskfy dela por um cano local. Um só por vez.
static class Sessao
{
    const int Validade = 15000;
    const int MaiorPedido = 1000000;
    static readonly Conferencia conferencia = new Conferencia();
    static readonly Maos maos = new Maos();
    static readonly object trava = new object();
    static int ultimo;
    static volatile bool ativo;
    static volatile bool parou;

    internal static int Rodar(int parent)
    {
#if !PROVA
        if (!WindowsIdentity.GetCurrent().IsSystem) return 1;
#endif
        string user = Guardado.Usuario();
        if (user == null) return 1;
        Thread watcher = new Thread(delegate ()
        {
            // Sem o serviço que o abriu, este também sai.
            try { using (Process service = Process.GetProcessById(parent)) service.WaitForExit(); } catch (ArgumentException) { }
            Environment.Exit(0);
        });
        watcher.IsBackground = true;
        watcher.Start();
#if !PROVA
        Thread sign = new Thread(Aviso.Vigiar);
        sign.IsBackground = true;
        sign.Start();
#endif
        PipeSecurity rules = new PipeSecurity();
        rules.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid, null), PipeAccessRights.FullControl, AccessControlType.Deny));
        rules.AddAccessRule(new PipeAccessRule(WindowsIdentity.GetCurrent().User, PipeAccessRights.FullControl, AccessControlType.Allow));
        rules.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(user), PipeAccessRights.ReadWrite, AccessControlType.Allow));
        // Com um só lugar, a criação falha se outro programa já tiver tomado este nome.
        using (NamedPipeServerStream pipe = new NamedPipeServerStream(Nome(), PipeDirection.InOut, 1, PipeTransmissionMode.Byte, PipeOptions.None, 1 << 16, 1 << 20, rules))
            for (; ; )
            {
                pipe.WaitForConnection();
                try
                {
                    uint session;
                    if (Nativo.GetNamedPipeClientSessionId(pipe.SafePipeHandle, out session) && session == Process.GetCurrentProcess().SessionId) Atender(pipe);
                }
                catch (IOException) { }
                finally
                {
                    Terminar();
                    try { pipe.Disconnect(); } catch (Exception error) { if (!(error is IOException || error is InvalidOperationException)) throw; }
                }
            }
    }

    static string Nome()
    {
#if PROVA
        return "taskfy-acesso-prova-" + Process.GetCurrentProcess().Id;
#else
        return "taskfy-acesso";
#endif
    }

    /// Alguém autorizado está usando agora.
    internal static bool Ativo { get { return ativo && unchecked(Environment.TickCount - ultimo) < Validade; } }

    /// O botão Encerrar do aviso.
    internal static void Parar()
    {
        parou = true;
        conferencia.Fechar();
        Terminar();
    }

    static void Terminar()
    {
        lock (trava)
        {
            ativo = false;
            conferencia.Trocar();
            Nativo.Entrar();
            maos.Soltar();
        }
    }

    static byte[] Ler(Stream pipe, int size)
    {
        byte[] data = new byte[size];
        for (int at = 0; at < size;)
        {
            int got = pipe.Read(data, at, size - at);
            if (got == 0) throw new EndOfStreamException();
            at += got;
        }
        return data;
    }

    static void Atender(Stream pipe)
    {
        JavaScriptSerializer json = new JavaScriptSerializer();
        for (; ; )
        {
            int size = BitConverter.ToInt32(Ler(pipe, 4), 0);
            if (size <= 0 || size > MaiorPedido) return;
            Dictionary<string, object> answer = new Dictionary<string, object>();
            byte[] body = new byte[0];
            try
            {
                Dictionary<string, object> asked = json.DeserializeObject(Encoding.UTF8.GetString(Ler(pipe, size))) as Dictionary<string, object>;
                body = Responder(asked ?? new Dictionary<string, object>(), answer);
            }
            catch (EndOfStreamException) { return; }
            catch (IOException) { return; }
            catch (Exception error) { answer["error"] = error.Message; }
            answer["full"] = conferencia.Desafio;
            if (parou) { parou = false; answer["stopped"] = true; }
            byte[] head = Encoding.UTF8.GetBytes(json.Serialize(answer));
            pipe.Write(BitConverter.GetBytes(head.Length), 0, 4);
            pipe.Write(BitConverter.GetBytes(body.Length), 0, 4);
            pipe.Write(head, 0, head.Length);
            pipe.Write(body, 0, body.Length);
        }
    }

    static string Texto(Dictionary<string, object> asked, string name)
    {
        object found;
        return asked.TryGetValue(name, out found) ? found as string : null;
    }

    static int Numero(Dictionary<string, object> asked, string name) { return Convert.ToInt32(asked[name], CultureInfo.InvariantCulture); }

    static byte[] Responder(Dictionary<string, object> asked, Dictionary<string, object> answer)
    {
        switch (Texto(asked, "do"))
        {
            case "ola":
                answer["version"] = Programa.Versao;
                break;
            case "soltar":
                Terminar();
                break;
            // Tirar poder não precisa de administrador.
            case "esquecer":
                Guardado.Esquecer(Texto(asked, "device"));
                Terminar();
                break;
            case "mao":
                lock (trava)
                {
                    string text = Texto(asked, "text");
                    if (!conferencia.Vale(Texto(asked, "device"), Convert.ToInt64(asked["count"], CultureInfo.InvariantCulture), text, Texto(asked, "sign")))
                    {
                        answer["refused"] = true;
                        break;
                    }
                    ultimo = Environment.TickCount;
                    ativo = true;
                    Nativo.Entrar();
                    answer["done"] = maos.Fazer(text);
                }
                break;
            case "tela":
                lock (trava)
                {
                    bool hidden = Nativo.Entrar();
                    // A área de trabalho comum o Taskfy já vê sozinho.
                    if (!hidden || !Ativo) { answer["secure"] = false; break; }
                    Nativo.Area area = new Nativo.Area { X = Numero(asked, "x"), Y = Numero(asked, "y"), Largura = Numero(asked, "w"), Altura = Numero(asked, "h") };
                    if (!Nativo.Monitores().Contains(area)) { answer["secure"] = false; break; }
                    byte[] image = Nativo.Copiar(area);
                    answer["secure"] = image != null;
                    int[] spot = Nativo.Cursor();
                    if (spot != null) answer["cursor"] = spot;
                    return image ?? new byte[0];
                }
            default:
                throw new InvalidOperationException("Pedido desconhecido.");
        }
        return new byte[0];
    }
}

/// O aviso por cima da tela de bloqueio e dos pedidos de administrador, onde o do Taskfy não aparece.
static class Aviso
{
    internal static void Vigiar()
    {
        for (; ; Thread.Sleep(300))
        {
            if (!Sessao.Ativo || !Nativo.Escondida()) continue;
            // Uma janela fica presa à área de trabalho em que a thread dela nasceu.
            Thread window = new Thread(Mostrar);
            window.SetApartmentState(ApartmentState.MTA);
            window.Start();
            window.Join();
        }
    }

    sealed class Janela : Form
    {
        protected override bool ShowWithoutActivation { get { return true; } }
        protected override CreateParams CreateParams
        {
            get { CreateParams all = base.CreateParams; all.ExStyle |= 0x08000000 | 0x80 | 0x8; return all; }  // Não toma o foco.
        }
    }

    static void Mostrar()
    {
        if (!Nativo.Entrar()) return;
        using (Janela form = Montar()) Application.Run(form);
    }

#if PROVA
    /// Desenha o aviso em uma área de trabalho que ninguém vê e guarda a imagem.
    internal static int Fotografar(string path)
    {
        int result = 1;
        Thread window = new Thread(delegate ()
        {
            if (!Nativo.EntrarEmOutra("taskfy-prova")) return;
            using (Janela form = Montar())
            {
                form.Shown += delegate
                {
                    using (Bitmap image = new Bitmap(form.Width, form.Height))
                    {
                        form.DrawToBitmap(image, new Rectangle(Point.Empty, form.Size));
                        image.Save(path);
                    }
                    result = 0;
                    form.Close();
                };
                Application.Run(form);
            }
        });
        window.SetApartmentState(ApartmentState.MTA);
        window.Start();
        window.Join();
        return result;
    }
#endif

    static Janela Montar()
    {
        Janela form = new Janela();
        Label text = new Label();
        Button stop = new Button();
        form.FormBorderStyle = FormBorderStyle.None;
        form.StartPosition = FormStartPosition.Manual;
        form.BackColor = Color.FromArgb(18, 50, 79);
        form.ForeColor = Color.White;
        form.Font = new Font("Segoe UI", 10f, FontStyle.Bold);
        form.AutoSize = true;
        form.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        form.TopMost = true;
        form.ShowInTaskbar = false;
        FlowLayoutPanel line = new FlowLayoutPanel();
        line.AutoSizeMode = AutoSizeMode.GrowAndShrink;
        line.AutoSize = true;
        line.WrapContents = false;
        line.Padding = new Padding(8);
        text.AutoSize = true;
        text.Text = "●  Outro aparelho está usando este computador";
        text.Margin = new Padding(6, 9, 12, 6);
        stop.AutoSize = true;
        stop.Text = "Encerrar";
        stop.FlatStyle = FlatStyle.Flat;
        stop.Click += delegate { Sessao.Parar(); };
        line.Controls.Add(text);
        line.Controls.Add(stop);
        form.Controls.Add(line);
        System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
        timer.Interval = 300;
        timer.Tick += delegate { if (!Sessao.Ativo || !Nativo.Escondida()) form.Close(); else form.TopMost = true; };
        form.Load += delegate
        {
            Rectangle area = Screen.PrimaryScreen.Bounds;
            form.Location = new Point(area.Left + (area.Width - form.Width) / 2, area.Top + 12);
            timer.Start();
        };
        form.FormClosed += delegate { timer.Dispose(); };
        return form;
    }
}

/// O serviço. Só abre o que trabalha na sessão da pessoa e o mantém aberto.
sealed class Vigia : ServiceBase
{
    readonly ManualResetEvent fim = new ManualResetEvent(false);
    Thread thread;

    internal Vigia() { ServiceName = Programa.Servico; CanShutdown = true; }

    protected override void OnStart(string[] args)
    {
        thread = new Thread(Vigiar);
        thread.Start();
    }

    protected override void OnStop() { fim.Set(); if (thread != null) thread.Join(5000); }
    protected override void OnShutdown() { OnStop(); }

    void Vigiar()
    {
        Process agent = null;
        uint where = uint.MaxValue;
        do
        {
            try
            {
                uint session = Nativo.WTSGetActiveConsoleSessionId();
                bool dead = agent == null || agent.HasExited;
                if (dead || session != where)
                {
                    if (!dead) { agent.Kill(); agent.WaitForExit(3000); }
                    if (agent != null) agent.Dispose();
                    agent = null;
                    where = session;
                    string user = Guardado.Usuario();
                    if (user != null && user == Nativo.UsuarioDaSessao(session)) agent = Nativo.Abrir(session, Application.ExecutablePath, "--sessao " + Process.GetCurrentProcess().Id);
                }
            }
            catch (Exception error)
            {
                try { EventLog.WriteEntry(ServiceName, error.ToString(), EventLogEntryType.Warning); } catch (Exception) { }
                if (fim.WaitOne(10000)) break;
            }
        } while (!fim.WaitOne(1500));
        try { if (agent != null && !agent.HasExited) agent.Kill(); } catch (Exception error) { if (!(error is Win32Exception || error is InvalidOperationException)) throw; }
    }
}

/// Roda uma vez, depois que a pessoa autorizou o administrador.
static class Instalar
{
    static string Pasta { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Taskfy"); } }
    static string Lugar { get { return Path.Combine(Pasta, "TaskfyAcesso.exe"); } }

    /// O mesmo número aparece no aparelho. Se for outro, a chave não é dele.
    internal static string Numero(byte[] point)
    {
        using (SHA256 hash = SHA256.Create())
        {
            byte[] sum = hash.ComputeHash(point);
            ulong number = 0;
            for (int i = 0; i < 8; i++) number = (number << 8) | sum[i];
            // Com doze algarismos, achar outra chave com o mesmo número levaria meses.
            string text = (number % 1000000000000UL).ToString("000000000000", CultureInfo.InvariantCulture);
            return text.Substring(0, 3) + " " + text.Substring(3, 3) + " " + text.Substring(6, 3) + " " + text.Substring(9);
        }
    }

    internal static int Ligar(string id, string name64, string point64, string user)
    {
        byte[] point = Guardado.LerChave(point64);
        if (!Guardado.IdValido(id)) throw new FormatException("O aparelho não é válido.");
        string sid = new SecurityIdentifier(user).Value;
        string name = Regex.Replace(Encoding.UTF8.GetString(Convert.FromBase64String(name64)), @"[\p{C}\s]+", " ").Trim();
        if (name.Length > 60) name = name.Substring(0, 60);
        string question = "Dar acesso completo a este computador para o aparelho \"" + name + "\"?\n\n"
            + "Número: " + Numero(point) + "\n"
            + "Confira se o mesmo número aparece no aparelho, na Tela remota, em Mais. Se for outro, clique em Não.\n\n"
            + "Com a tela remota aberta, esse aparelho vai poder responder aos pedidos de administrador, usar os programas de "
            + "administrador e desbloquear a tela com a sua senha. Quem estiver com ele desbloqueado nas mãos também.";
        if (MessageBox.Show(question, "Taskfy: acesso completo", MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) return 2;
        Servicos.Parar();
        Directory.CreateDirectory(Pasta);
        // Daqui em diante só um administrador muda o programa: a pasta é protegida pelo Windows.
        if (!string.Equals(Application.ExecutablePath, Lugar, StringComparison.OrdinalIgnoreCase))
            Tentar(delegate { File.Copy(Application.ExecutablePath, Lugar, true); });
        Guardado.Guardar(id, name, point64, sid);
        Servicos.Criar("\"" + Lugar + "\" --servico");
        return 0;
    }

    internal static int Desligar()
    {
        Servicos.Parar();
        Servicos.Apagar();
        Guardado.EsquecerTudo();
        if (string.Equals(Application.ExecutablePath, Lugar, StringComparison.OrdinalIgnoreCase)) return 0;
        if (File.Exists(Lugar)) Tentar(delegate { File.Delete(Lugar); });
        if (Directory.Exists(Pasta) && Directory.GetFileSystemEntries(Pasta).Length == 0) Directory.Delete(Pasta);
        return 0;
    }

    /// O programa que acabou de parar ainda segura o arquivo por um instante.
    static void Tentar(Action work)
    {
        for (int turn = 0; ; turn++)
        {
            try { work(); return; }
            catch (Exception error)
            {
                if (turn >= 20 || !(error is IOException || error is UnauthorizedAccessException)) throw;
                Thread.Sleep(250);
            }
        }
    }
}

static class Servicos
{
    [DllImport("advapi32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr OpenSCManager(string machine, string database, uint access);
    [DllImport("advapi32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateService(IntPtr manager, string name, string shown, uint access, uint type, uint start, uint error, string path, string group, IntPtr tag, string needs, string account, string password);
    [DllImport("advapi32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr OpenService(IntPtr manager, string name, uint access);
    [DllImport("advapi32", SetLastError = true)]
    static extern bool DeleteService(IntPtr service);
    [DllImport("advapi32")]
    static extern bool CloseServiceHandle(IntPtr handle);

    static bool Existe()
    {
        foreach (ServiceController one in ServiceController.GetServices())
            using (one) if (one.ServiceName == Programa.Servico) return true;
        return false;
    }

    internal static void Parar()
    {
        if (!Existe()) return;
        using (ServiceController service = new ServiceController(Programa.Servico))
        {
            if (service.Status == ServiceControllerStatus.Stopped) return;
            if (service.CanStop) service.Stop();
            service.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(15));
        }
    }

    internal static void Criar(string command)
    {
        if (!Existe())
        {
            IntPtr manager = OpenSCManager(null, null, 0x0002);
            if (manager == IntPtr.Zero) throw new Win32Exception();
            try
            {
                IntPtr made = CreateService(manager, Programa.Servico, "Taskfy: acesso completo da Tela remota", 0x0010, 0x10, 2, 1, command, null, IntPtr.Zero, null, null, null);
                if (made == IntPtr.Zero) throw new Win32Exception();
                CloseServiceHandle(made);
            }
            finally { CloseServiceHandle(manager); }
        }
        using (ServiceController service = new ServiceController(Programa.Servico))
        {
            service.Start();
            service.WaitForStatus(ServiceControllerStatus.Running, TimeSpan.FromSeconds(15));
        }
    }

    internal static void Apagar()
    {
        if (!Existe()) return;
        IntPtr manager = OpenSCManager(null, null, 0x0001);
        if (manager == IntPtr.Zero) throw new Win32Exception();
        try
        {
            IntPtr service = OpenService(manager, Programa.Servico, 0x10000);
            if (service == IntPtr.Zero) throw new Win32Exception();
            try { if (!DeleteService(service)) throw new Win32Exception(); }
            finally { CloseServiceHandle(service); }
        }
        finally { CloseServiceHandle(manager); }
    }
}

/// As chamadas do Windows.
static class Nativo
{
    internal struct Area { internal int X, Y, Largura, Altura; internal bool Principal { get { return X == 0 && Y == 0; } } }

    [StructLayout(LayoutKind.Sequential)]
    internal struct MouseInput { public int X, Y; public uint Data, Flags, Time; public IntPtr Extra; }
    [StructLayout(LayoutKind.Sequential)]
    internal struct KeyInput { public ushort Code, Scan; public uint Flags, Time; public IntPtr Extra; }
    [StructLayout(LayoutKind.Explicit)]
    internal struct Either { [FieldOffset(0)] public MouseInput Mouse; [FieldOffset(0)] public KeyInput Key; }
    [StructLayout(LayoutKind.Sequential)]
    internal struct Input { public uint Kind; public Either What; }

    [StructLayout(LayoutKind.Sequential)]
    struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)]
    struct Spot { public int X, Y; }
    [StructLayout(LayoutKind.Sequential)]
    struct BitmapInfo { public int Size, Width, Height; public short Planes, Bits; public int Compression, Bytes, PerX, PerY, Used, Important, Colors; }
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    struct StartupInfo
    {
        public int Size; public string Reserved, Desktop, Title; public int X, Y, Width, Height, Columns, Rows, Fill, Flags;
        public short Show, More; public IntPtr MoreData, In, Out, Error;
    }
    [StructLayout(LayoutKind.Sequential)]
    struct ProcessInfo { public IntPtr Process, Thread; public int ProcessId, ThreadId; }

    delegate bool OnMonitor(IntPtr monitor, IntPtr dc, ref Rect area, IntPtr data);

    [DllImport("user32", SetLastError = true)] static extern uint SendInput(int count, Input[] items, int size);
    [DllImport("user32")] static extern uint MapVirtualKey(uint code, uint kind);
    [DllImport("user32", CharSet = CharSet.Unicode)] static extern short VkKeyScan(char letter);
    [DllImport("user32")] static extern int GetSystemMetrics(int index);
    [DllImport("user32")] static extern bool GetCursorPos(out Spot spot);
    [DllImport("user32")] static extern bool EnumDisplayMonitors(IntPtr dc, IntPtr clip, OnMonitor each, IntPtr data);
    [DllImport("user32", SetLastError = true)] static extern IntPtr OpenInputDesktop(uint flags, bool inherit, uint access);
    [DllImport("user32", SetLastError = true)] static extern bool SetThreadDesktop(IntPtr desktop);
    [DllImport("user32")] static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("user32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool GetUserObjectInformation(IntPtr handle, int index, StringBuilder text, int size, out int needed);
    [DllImport("user32")] static extern IntPtr GetDC(IntPtr window);
    [DllImport("user32")] static extern int ReleaseDC(IntPtr window, IntPtr dc);
    [DllImport("gdi32")] static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32")] static extern IntPtr CreateDIBSection(IntPtr dc, ref BitmapInfo info, uint use, out IntPtr place, IntPtr section, uint offset);
    [DllImport("gdi32")] static extern IntPtr SelectObject(IntPtr dc, IntPtr thing);
    [DllImport("gdi32")] static extern bool DeleteObject(IntPtr thing);
    [DllImport("gdi32")] static extern bool DeleteDC(IntPtr dc);
    [DllImport("gdi32")] static extern bool BitBlt(IntPtr to, int x, int y, int width, int height, IntPtr from, int left, int top, uint how);
    [DllImport("kernel32")] internal static extern uint WTSGetActiveConsoleSessionId();
    [DllImport("kernel32", SetLastError = true)]
    internal static extern bool GetNamedPipeClientSessionId(Microsoft.Win32.SafeHandles.SafePipeHandle pipe, out uint session);
    [DllImport("kernel32")] static extern bool CloseHandle(IntPtr handle);
    [DllImport("wtsapi32", SetLastError = true)] static extern bool WTSQueryUserToken(uint session, out IntPtr token);
    [DllImport("advapi32", SetLastError = true)] static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
    [DllImport("advapi32", SetLastError = true)]
    static extern bool DuplicateTokenEx(IntPtr token, uint access, IntPtr rules, int level, int type, out IntPtr copy);
    [DllImport("advapi32", SetLastError = true)] static extern bool SetTokenInformation(IntPtr token, int what, ref uint value, int size);
    [DllImport("advapi32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CreateProcessAsUser(IntPtr token, string program, StringBuilder command, IntPtr a, IntPtr b, bool inherit, uint flags, IntPtr environment, string folder, ref StartupInfo start, out ProcessInfo made);

    // O que chega ao computador

    internal static Input Mouse(uint flags, int x, int y, int data)
    {
        Input item = new Input();
        item.What.Mouse = new MouseInput { X = x, Y = y, Data = unchecked((uint)data), Flags = flags };
        return item;
    }

    internal static Input Tecla(ushort code, ushort scan, uint flags)
    {
        Input item = new Input { Kind = 1 };
        item.What.Key = new KeyInput { Code = code, Scan = scan, Flags = flags };
        return item;
    }

    internal static bool Enviar(List<Input> items)
    {
        if (items.Count == 0) return true;
#if PROVA
        // Nas provas nada chega ao mouse nem ao teclado.
        foreach (Input item in items)
            Console.Error.WriteLine(item.Kind == 0
                ? string.Format("mouse {0} {1} {2} {3}", item.What.Mouse.Flags, item.What.Mouse.X, item.What.Mouse.Y, unchecked((int)item.What.Mouse.Data))
                : string.Format("tecla {0} {1} {2}", item.What.Key.Code, item.What.Key.Code == 0 ? item.What.Key.Scan : 0, item.What.Key.Flags));
        return true;
#else
        return SendInput(items.Count, items.ToArray(), Marshal.SizeOf(typeof(Input))) == items.Count;
#endif
    }

    internal static ushort Posicao(ushort code) { return (ushort)MapVirtualKey(code, 0); }
    internal static short TeclaDaLetra(char letter) { return VkKeyScan(letter); }
    internal static bool Trocados() { return GetSystemMetrics(23) != 0; }
    internal static Area Inteira() { return new Area { X = GetSystemMetrics(76), Y = GetSystemMetrics(77), Largura = GetSystemMetrics(78), Altura = GetSystemMetrics(79) }; }

    internal static int[] Cursor()
    {
        Spot spot;
        return GetCursorPos(out spot) ? new int[] { spot.X, spot.Y } : null;
    }

    /// O principal primeiro e os outros da esquerda para a direita, como em screen.py.
    internal static List<Area> Monitores()
    {
        List<Area> found = new List<Area>();
        EnumDisplayMonitors(IntPtr.Zero, IntPtr.Zero, delegate (IntPtr monitor, IntPtr dc, ref Rect area, IntPtr data)
        {
            found.Add(new Area { X = area.Left, Y = area.Top, Largura = area.Right - area.Left, Altura = area.Bottom - area.Top });
            return true;
        }, IntPtr.Zero);
        found.Sort(delegate (Area a, Area b)
        {
            if (a.Principal != b.Principal) return a.Principal ? -1 : 1;
            return a.X != b.X ? a.X.CompareTo(b.X) : a.Y.CompareTo(b.Y);
        });
        return found;
    }

    // A área de trabalho que está na frente

    [ThreadStatic] static IntPtr atual;

    static string NomeDe(IntPtr desktop)
    {
        StringBuilder name = new StringBuilder(256);
        int needed;
        return GetUserObjectInformation(desktop, 2, name, name.Capacity * 2, out needed) ? name.ToString() : "";
    }

    /// Se a tela de bloqueio ou um pedido de administrador está na frente.
    internal static bool Escondida()
    {
        IntPtr desktop = OpenInputDesktop(0, false, 0x0001);
        if (desktop == IntPtr.Zero) return true;
        string name = NomeDe(desktop);
        CloseDesktop(desktop);
        return !name.Equals("Default", StringComparison.OrdinalIgnoreCase);
    }

    /// Leva esta thread para a que está na frente. Devolve se ela é uma das que os outros programas não veem.
    internal static bool Entrar()
    {
        IntPtr desktop = OpenInputDesktop(0, false, 0x10000000);
        if (desktop == IntPtr.Zero) return false;
        if (!SetThreadDesktop(desktop))
        {
#if PROVA
            Console.Error.WriteLine("nao entrou");
#endif
            CloseDesktop(desktop);
            return false;
        }
        if (atual != IntPtr.Zero) CloseDesktop(atual);
        atual = desktop;
        return !NomeDe(desktop).Equals("Default", StringComparison.OrdinalIgnoreCase);
    }

#if PROVA
    [DllImport("user32", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr CreateDesktop(string name, IntPtr device, IntPtr mode, uint flags, uint access, IntPtr rules);

    internal static bool EntrarEmOutra(string name)
    {
        IntPtr desktop = CreateDesktop(name, IntPtr.Zero, IntPtr.Zero, 0, 0x10000000, IntPtr.Zero);
        return desktop != IntPtr.Zero && SetThreadDesktop(desktop);
    }
#endif

    /// Azul, verde, vermelho e um byte sem uso por ponto. Nulo quando o Windows não deixa.
    internal static byte[] Copiar(Area area)
    {
        BitmapInfo info = new BitmapInfo { Size = 40, Width = area.Largura, Height = -area.Altura, Planes = 1, Bits = 32 };
        IntPtr screen = GetDC(IntPtr.Zero), memory = CreateCompatibleDC(screen), place;
        IntPtr bitmap = CreateDIBSection(memory, ref info, 0, out place, IntPtr.Zero, 0);
        try
        {
            if (bitmap == IntPtr.Zero) return null;
            IntPtr before = SelectObject(memory, bitmap);
            bool done = BitBlt(memory, 0, 0, area.Largura, area.Altura, screen, area.X, area.Y, 0x00CC0020);
            byte[] data = null;
            if (done)
            {
                data = new byte[area.Largura * area.Altura * 4];
                Marshal.Copy(place, data, 0, data.Length);
            }
            SelectObject(memory, before);
            return data;
        }
        finally
        {
            if (bitmap != IntPtr.Zero) DeleteObject(bitmap);
            DeleteDC(memory);
            ReleaseDC(IntPtr.Zero, screen);
        }
    }

    // Do serviço para a sessão da pessoa

    internal static string UsuarioDaSessao(uint session)
    {
        IntPtr token;
        if (session == uint.MaxValue || !WTSQueryUserToken(session, out token)) return null;
        try { using (WindowsIdentity user = new WindowsIdentity(token)) return user.User.Value; }
        finally { CloseHandle(token); }
    }

    internal static Process Abrir(uint session, string program, string arguments)
    {
        IntPtr own, copy = IntPtr.Zero;
        if (!OpenProcessToken(Process.GetCurrentProcess().Handle, 0x0002 | 0x0008, out own)) throw new Win32Exception();
        try
        {
            if (!DuplicateTokenEx(own, 0x02000000, IntPtr.Zero, 1, 1, out copy)) throw new Win32Exception();
            if (!SetTokenInformation(copy, 12, ref session, 4)) throw new Win32Exception();
            StartupInfo start = new StartupInfo { Desktop = @"winsta0\default" };
            start.Size = Marshal.SizeOf(typeof(StartupInfo));
            ProcessInfo made;
            StringBuilder command = new StringBuilder("\"" + program + "\" " + arguments);
            if (!CreateProcessAsUser(copy, program, command, IntPtr.Zero, IntPtr.Zero, false, 0x08000000, IntPtr.Zero, Path.GetDirectoryName(program), ref start, out made)) throw new Win32Exception();
            try { return Process.GetProcessById(made.ProcessId); }
            finally { CloseHandle(made.Thread); CloseHandle(made.Process); }
        }
        finally
        {
            if (copy != IntPtr.Zero) CloseHandle(copy);
            CloseHandle(own);
        }
    }
}
