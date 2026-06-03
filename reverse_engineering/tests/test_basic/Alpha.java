package demo;

import java.util.List;

public class Alpha {
    private Beta betaField;

    public Beta getBeta() {
        return betaField;
    }

    public List<Gamma> getGammas() {
        return null;
    }

    public void useDelta(Delta d) {
    }

    public void useEpsilons(List<Epsilon> list) {
    }

    public void locals() {
        Beta b = new Beta();
        List<Gamma> g = null;
    }
    
    // Внутренний класс
    class InnerAlpha {
        public Alpha getAlpha() {
            return Alpha.this; // возвращает экземпляр внешнего класса Alpha
        }
    }
}